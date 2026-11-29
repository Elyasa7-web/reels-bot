"""Frame renderer. Rings are drawn analytically per pixel (ring index + gap test),
so thousands of rings cost the same as a few. A bloom pass, anti-aliased gap
edges and a vignette give the glossy look. Runs inside worker processes."""
import colorsys
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter

from sim import FrameState, Scene

THEMES = {
    "aurora": {"a": (40, 230, 190), "b": (170, 100, 255), "c": (70, 150, 255), "glow": 0.22, "core": (8, 12, 28)},
    "gold":   {"a": (255, 185, 70), "b": (255, 130, 35), "c": (255, 235, 175), "glow": 0.8, "core": (22, 14, 6)},
    "mono":   {"a": (235, 235, 245), "b": (190, 170, 220), "c": (150, 200, 190), "glow": 0.12, "core": (6, 8, 8)},
    "sunset": {"a": (255, 90, 140), "b": (255, 170, 60), "c": (150, 80, 255), "glow": 0.4, "core": (20, 6, 16)},
    "neon":   {"a": (0, 240, 255), "b": (255, 40, 200), "c": (120, 255, 120), "glow": 0.3, "core": (6, 4, 16)},
    "ice":    {"a": (210, 240, 255), "b": (90, 170, 255), "c": (255, 255, 255), "glow": 0.35, "core": (4, 10, 20)},
    "ember":  {"a": (255, 70, 40), "b": (255, 160, 60), "c": (255, 220, 120), "glow": 0.55, "core": (18, 4, 2)},
}
FONT_CANDIDATES = [
    str(Path(__file__).with_name("fonts") / "counter.ttf"),          # bundled font (optional)
    "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",  # Windows
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",            # Linux / GitHub Actions
    "DejaVuSans-Bold.ttf",
]
BLOOM_SCALE = 4

_G: dict = {}  # per-process cache (grids, noise, theme, font)


def init_worker(w: int, h: int, scene: Scene, theme_name: str, audio: dict, fx: dict) -> None:
    ys, xs = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    dx, dy = (xs - cx).astype(np.float32), (ys - cy).astype(np.float32)
    r = np.sqrt(dx * dx + dy * dy)
    th = THEMES[theme_name]
    vig = 1.0 - 0.45 * np.clip((r / (0.5 * math.hypot(w, h))) ** 2, 0, 1)
    _G.update(
        w=w, h=h, cx=cx, cy=cy, r=r, theta=np.arctan2(dy, dx).astype(np.float32), scene=scene,
        offs=np.asarray(scene.offsets, np.float32), theme=th, audio=audio, fx=fx,
        font=_load_font(120), outside=r >= scene.inner_r,
        falloff=np.clip(1.25 - r / 1500, 0.35, 1.0).astype(np.float32),
        glow_base=np.exp(-np.maximum(r - scene.inner_r, 0) / 420).astype(np.float32),
        vignette=vig.astype(np.float32)[..., None],
        core_sparkle=(np.random.default_rng(scene.seed).random((h, w)) > 0.9975) & (r < scene.inner_r - 8),
        cols=[np.array(th[x], np.float32) / 255 for x in "abc"],
    )


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_frame(args: tuple[int, FrameState]) -> bytes:
    idx, st = args
    au = _G["audio"]
    j = min(idx, len(au["env"]) - 1)
    env, beat = float(au["env"][j]), float(au["beat"][j])
    if st.outro >= 0:
        buf = _draw_outro(j, st)
        text = None
    else:
        buf = _draw_rings(st, env, beat)
        buf = np.maximum(buf, _draw_sprites(st))
        text = str(max(0, _G["scene"].rings - st.removed))
    buf = _post(buf, beat)
    img = Image.fromarray(buf, "RGB")
    if text:
        ImageDraw.Draw(img).text((_G["cx"], _G["cy"]), text, font=_G["font"], fill=(255, 255, 255),
                                 anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
    return img.tobytes()


def _draw_rings(st: FrameState, env: float, beat: float) -> np.ndarray:
    """Ring k sits at radius inner_r + (k - s_disp) * spacing. The innermost living
    ring (k == removed) is the bright border of the core and has a gap too — the
    ball breaks out through it."""
    g, sc, th = _G, _G["scene"], _G["theme"]
    r, theta = g["r"], g["theta"]
    sp = np.float32(sc.spacing)
    u = (r - sc.inner_r) / sp + np.float32(st.s_disp)
    kf = np.floor(u + 0.5)
    k = kf.astype(np.int32)
    dist = (u - kf) * sp                                   # px from ring centre line
    is_border = k == st.removed
    width = np.where(is_border, np.float32(2.3), np.float32(1.45))
    line = np.exp(-(dist / width) ** 2)
    gap_c = np.float32(st.rot) + g["offs"][np.clip(k, 0, len(g["offs"]) - 1)]
    diff = np.abs(np.mod(theta - gap_c + np.float32(math.pi), np.float32(2 * math.pi)) - np.float32(math.pi))
    edge = np.clip((diff - np.float32(st.hw)) * r / np.float32(1.2), 0, 1)   # AA gap edge
    alive = (k >= st.removed) & (k < sc.rings)
    vis = alive * edge

    m = 0.5 + 0.5 * np.sin(kf * np.float32(0.06) + np.float32(st.t * 0.8))
    a, b, c = g["cols"]
    col = a * (1 - m[..., None]) + b * m[..., None]
    col = np.where(is_border[..., None], c * 0.35 + 0.65, col)  # border ring: near white

    bright = np.float32(0.72 + 0.18 * env + 0.25 * beat + 0.15 * st.hit_flash) * g["falloff"]
    bright = np.where(is_border, np.float32(1.15 + 0.3 * beat + 0.3 * st.hit_flash), bright)
    out = col * (line * bright * vis)[..., None]
    halo = np.float32(th["glow"] * 0.35 * (0.4 + 0.6 * env + 0.4 * beat)) * g["glow_base"]
    out += col * (halo * alive)[..., None]

    # dark core inside the border ring, with "star dust" that shows while escaping
    r_border = sc.inner_r + (st.removed - st.s_disp) * sc.spacing
    inside = r < np.float32(r_border - 2.5)
    out[inside] = np.array(th["core"], np.float32) / 255
    out[inside & g["core_sparkle"]] += np.float32((0.1 + 0.9 * st.open) * (0.6 + 0.4 * beat))
    return out


def _hue_rgb(h: float, v: float = 1.0, s: float = 0.8) -> tuple:
    return tuple(int(x * 255 * v) for x in colorsys.hsv_to_rgb(h, s, 1.0))


def _draw_sprites(st: FrameState) -> np.ndarray:
    """Particles, comet trail and ball on a black layer (they get bloom later)."""
    g, sc = _G, _G["scene"]
    img = Image.new("RGB", (g["w"], g["h"]))
    d = ImageDraw.Draw(img)
    cx, cy = g["cx"], g["cy"]
    th_c = g["theme"]["c"]
    for x, y, life, size in st.particles:
        s = size * (0.4 + 0.6 * life)
        col = tuple(int(v * life) for v in th_c)
        d.ellipse((cx + x - s, cy + y - s, cx + x + s, cy + y + s), fill=col)
    pts = st.trail[:10]
    n = len(pts)
    for i in range(n - 1, 0, -1):
        f = 1 - i / n
        (x0, y0), (x1, y1) = pts[i], pts[i - 1]
        d.line((cx + x0, cy + y0, cx + x1, cy + y1), fill=_hue_rgb(st.hue, 0.2 + 0.7 * f),
               width=max(2, int(sc.ball_r * 1.7 * f)))
    bx, by = st.ball
    for rad, col in ((sc.ball_r, _hue_rgb(st.hue)), (sc.ball_r * 0.5, (255, 255, 255))):
        d.ellipse((cx + bx - rad, cy + by - rad, cx + bx + rad, cy + by + rad), fill=col)
    return np.asarray(img, np.float32) / 255


def _post(buf: np.ndarray, beat: float) -> np.ndarray:
    """Bloom (bright-pass, blur at 1/4 res, upsample, add) + vignette → uint8."""
    g, fx = _G, _G["fx"]
    h, w = g["h"], g["w"]
    s = BLOOM_SCALE
    small = buf[: h // s * s, : w // s * s].reshape(h // s, s, w // s, s, 3).mean(axis=(1, 3))
    bright = np.clip(small - 0.55, 0, None)
    rad = fx["bloom_radius"]
    blur = gaussian_filter(bright, (rad, rad, 0)) + 0.5 * gaussian_filter(bright, (rad * 3, rad * 3, 0))
    up = np.repeat(np.repeat(blur, s, axis=0), s, axis=1)
    out = buf.copy()
    out[: up.shape[0], : up.shape[1]] += up * np.float32(fx["bloom_strength"] * (1 + 0.4 * beat))
    out *= g["vignette"]
    # filmic soft shoulder so highlights glow instead of clipping flat
    out = out / (1 + np.maximum(out - 0.85, 0))
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)


def _draw_outro(j: int, st: FrameState) -> np.ndarray:
    g, sc = _G, _G["scene"]
    img = Image.new("RGB", (g["w"], g["h"]))
    d = ImageDraw.Draw(img)
    spec = g["audio"]["spectrum"][j]
    fade = 1.0 if st.outro < 0.55 else max(0.0, 1 - (st.outro - 0.55) / 0.45)
    grow = min(1.0, st.outro / 0.12)
    cx, cy, rad = g["cx"], g["cy"], sc.inner_r * 0.8
    bars = np.concatenate([spec, spec[::-1]])
    nb = len(bars)
    for i, v in enumerate(bars):
        a = i / nb * 2 * math.pi - math.pi / 2
        ln = 10 + float(v) * 170 * grow
        x0, y0 = cx + math.cos(a) * rad, cy + math.sin(a) * rad
        d.line((x0, y0, x0 + math.cos(a) * ln, y0 + math.sin(a) * ln), fill=_hue_rgb(i / nb, fade), width=7)
    wob = [(cx + math.cos(a) * (rad - 14 + 10 * math.sin(a * 6 + j * 0.1) * grow),
            cy + math.sin(a) * (rad - 14 + 10 * math.sin(a * 6 + j * 0.1) * grow))
           for a in np.linspace(0, 2 * math.pi, 160)]
    w = int(230 * fade)
    d.line(wob + [wob[0]], fill=(w, w, w), width=4)
    return np.asarray(img, np.float32) / 255


def save_thumbnail(frame_bytes: bytes, w: int, h: int, path: Path) -> None:
    Image.frombytes("RGB", (w, h), frame_bytes).save(path, quality=92)
