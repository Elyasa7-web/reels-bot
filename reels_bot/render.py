"""Frame renderer. Rings are drawn analytically per pixel (ring index + gap test),
so thousands of rings cost the same as a few. A bloom pass, anti-aliased gap
edges and a vignette give the glossy look. Runs inside worker processes."""
import colorsys
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter

import effects
from sim import FrameState, Scene, shape_norm, wall_scale

THEMES = {
    "aurora": {"a": (40, 230, 190), "b": (170, 100, 255), "c": (70, 150, 255), "glow": 0.22, "core": (8, 12, 28), "neon": (255, 60, 170)},
    "gold":   {"a": (255, 185, 70), "b": (255, 130, 35), "c": (255, 235, 175), "glow": 0.8, "core": (22, 14, 6), "neon": (255, 70, 60)},
    "mono":   {"a": (235, 235, 245), "b": (190, 170, 220), "c": (150, 200, 190), "glow": 0.12, "core": (6, 8, 8), "neon": (255, 45, 95)},
    "sunset": {"a": (255, 90, 140), "b": (255, 170, 60), "c": (150, 80, 255), "glow": 0.4, "core": (20, 6, 16), "neon": (70, 220, 255)},
    "neon":   {"a": (0, 240, 255), "b": (255, 40, 200), "c": (120, 255, 120), "glow": 0.3, "core": (6, 4, 16), "neon": (255, 255, 255)},
    "ice":    {"a": (210, 240, 255), "b": (90, 170, 255), "c": (255, 255, 255), "glow": 0.35, "core": (4, 10, 20), "neon": (255, 60, 140)},
    "ember":  {"a": (255, 70, 40), "b": (255, 160, 60), "c": (255, 220, 120), "glow": 0.55, "core": (18, 4, 2), "neon": (255, 235, 200)},
}
FONT_CANDIDATES = [
    str(Path(__file__).with_name("fonts") / "counter.ttf"),          # bundled font (optional)
    "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",  # Windows
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",            # Linux / GitHub Actions
    "DejaVuSans-Bold.ttf",
]
BLOOM_SCALE = 4
MUSIC_REACTIVE = True     # beat waves, bass-driven neon and ball glow, loudness-driven brightness
CLEAN_SCENE = True        # no speed lines, dust, star dust or shake: smooth like the top reels
BALL_STYLE = "white"      # "white": clean glowing ball (2026-12-18); "classic": coloured + sparkles

_G: dict = {}  # per-process cache (grids, noise, theme, font)


def init_worker(w: int, h: int, scene: Scene, theme_name: str, audio: dict, fx: dict) -> None:
    ys, xs = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    dx, dy = (xs - cx).astype(np.float32), (ys - cy).astype(np.float32)
    r_eu = np.sqrt(dx * dx + dy * dy)
    theta = np.arctan2(dy, dx).astype(np.float32)
    # ring geometry works in the shape's norm: circles, squares, hexagons… alike
    r = shape_norm(r_eu, theta, scene.sides, scene.shape_phase).astype(np.float32)
    th = THEMES[theme_name]
    vig = 1.0 - 0.45 * np.clip((r_eu / (0.5 * math.hypot(w, h))) ** 2, 0, 1)
    _G.update(
        w=w, h=h, cx=cx, cy=cy, r=r, theta=theta, scene=scene,
        offs=np.asarray(scene.offsets, np.float32), theme=th, audio=audio, fx=fx,
        font=_load_font(120), outside=r >= scene.inner_r,
        falloff=np.clip(1.25 - r_eu / 1500, 0.35, 1.0).astype(np.float32),
        glow_base=np.exp(-np.maximum(r - scene.inner_r, 0) / 420).astype(np.float32),
        vignette=vig.astype(np.float32)[..., None],
        core_sparkle=(np.random.default_rng(scene.seed).random((h, w)) > 0.9975) & (r < scene.inner_r - 8),
        cols=[np.array(th[x], np.float32) / 255 for x in "abc"],
        cols2=[np.array(THEMES[fx.get("theme2", theme_name)][x], np.float32) / 255 for x in "abc"],
        footage=np.load(fx["footage"], mmap_mode="r") if fx.get("footage") else None,
        dust=_make_dust(scene.seed),
        grain=effects.make_grain(h, w, scene.seed),
        fonts={},
    )
    ann = np.flatnonzero(((r > scene.inner_r - 40) & (r < scene.inner_r + 90)).ravel())
    _G.update(ann_idx=ann, ann_r=r.ravel()[ann], ann_theta=_G["theta"].ravel()[ann])


def _make_dust(seed: int, n: int = 2600) -> dict:
    """Sparkle ring that orbits just outside the core border while escaping."""
    rng = np.random.default_rng(seed + 7)
    return {"ang": rng.uniform(0, 2 * math.pi, n), "off": rng.gamma(1.6, 11.0, n) + 3,
            "spd": rng.normal(0.35, 0.25, n), "tw": rng.uniform(0, 2 * math.pi, n),
            "size": rng.choice([1, 1, 1, 2], n)}


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _font(size: int) -> ImageFont.FreeTypeFont:
    size = int(size // 4 * 4)
    if size not in _G["fonts"]:
        _G["fonts"][size] = _load_font(size)
    return _G["fonts"][size]


def render_frame(args: tuple[int, FrameState]) -> bytes:
    idx, st = args
    au = _G["audio"]
    j = min(idx, len(au["env"]) - 1)
    env, beat = float(au["env"][j]), float(au["beat"][j])
    spec = au.get("spectrum")
    bass = float(np.mean(spec[j, :3])) if spec is not None and len(spec) else 0.0
    _G.update(beat_now=beat, bass=bass)
    if st.outro >= 0:
        buf = _draw_outro(j, st)
        # the counter stays on "0" through the burst, then the loop dissolves into "2000"
        text = "0" if st.outro < _G["fx"].get("loop_from", 2.0) else None
    else:
        fin = _G["fx"].get("finale_start", 10 ** 9)
        push = 0.07 * _smooth((idx - fin) / (_G["fx"].get("fps", 60) * 6.0))  # slow finale push-in
        zoom = 1.0 + (0.032 if MUSIC_REACTIVE else 0.022) * beat + 0.03 * max(0.0, 1 - st.shock_age / 0.5) + push
        _G["zoom"] = zoom
        buf = _draw_rings(st, env, beat, idx)
        _draw_ripples(buf, st)
        if not CLEAN_SCENE:
            _draw_dust(buf, st, beat)
        buf = np.maximum(buf, _draw_sprites(st))
        if not CLEAN_SCENE:
            _add_speed_lines(buf, st, idx)
        text = str(max(0, _G["scene"].rings - st.removed))
        shake = 0.0 if CLEAN_SCENE else 9.0 * max(0.0, 1 - st.shock_age / 0.3)  # breakout shake
        if shake > 0.6:
            rng = np.random.default_rng(idx)
            buf = np.roll(buf, (int(rng.uniform(-shake, shake)), int(rng.uniform(-shake, shake))), axis=(0, 1))
        buf = effects.impact_punch(buf, effects.punch_amount(st.shock_age))
    buf = _post(buf, beat, idx)
    img = Image.fromarray(buf, "RGB")
    _draw_overlays(img, st, idx)
    if text:
        pop = max(0.0, 1 - st.shock_age / 0.35) + 0.07 * beat        # counter "pops" on breakouts
        if st.outro >= 0:
            pop = 1.6 * max(0.0, 1 - st.outro / 0.25)                 # "0" slams in with the burst
        ImageDraw.Draw(img).text((_G["cx"], _G["cy"]), text, font=_font(120 * (1 + 0.22 * pop)),
                                 fill=(255, 255, 255), anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
        if st.outro < 0:
            _draw_hook(img, st.t)
    # seamless loop: the last moments dissolve into the very first frame
    loop = _G["fx"].get("loop_from", 2.0)
    if st.outro >= loop:
        a = _smooth((st.outro - loop) / max(1e-6, 1 - loop))
        img = Image.blend(img, _first_frame(), a)
    return img.tobytes()


def _add_speed_lines(buf: np.ndarray, st: FrameState, idx: int) -> None:
    """Radial streaks while the ball is escaping (new pattern every 2 frames)."""
    g, sc = _G, _G["scene"]
    r_border = (sc.inner_r + (st.removed - st.s_disp) * sc.spacing) * g.get("zoom", 1.0)
    lines = effects.speed_lines(g["w"], g["h"], r_border, 0.55 * st.open, sc.seed + idx // 2)
    if lines is not None:
        buf += lines * (np.float32(0.45) + 0.55 * _palette(idx)[2])


def _draw_overlays(img: Image.Image, st: FrameState, idx: int) -> None:
    """Thin progress bar and the series badge — no other text: a clean screen keeps the
    eye on the counter (mid-video captions like "ALMOST FREE…" were dropped)."""
    sc, fx = _G["scene"], _G["fx"]
    if st.outro < 0:
        pal = _palette(idx)
        ca, cb = (tuple(int(255 * min(1.0, float(v))) for v in pal[k]) for k in (0, 1))
        # s_disp is continuous, so the bar glides instead of jumping ring by ring
        effects.progress_bar(img, st.s_disp / max(1, sc.rings), ca, cb, st.t)
    if fx.get("episode") and st.outro < 0:               # series badge: "PART 12"
        ImageDraw.Draw(img).text((_G["cx"], _G["h"] * 0.86), f"PART {fx['episode']}", font=_font(48),
                                 fill=(225, 225, 235), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _palette(idx: int) -> list:
    """Theme colours; on the finale drop they glide into a second theme."""
    g = _G
    fin = g["fx"].get("finale_start")
    if fin is None or idx < fin:
        return g["cols"]
    m = np.float32(_smooth((idx - fin) / (g["fx"].get("fps", 60) * 1.2)))
    return [c1 * (1 - m) + c2 * m for c1, c2 in zip(g["cols"], g["cols2"])]


def _first_frame() -> Image.Image:
    if "first_img" not in _G:
        st0 = _G["fx"]["first_state"]
        _G["first_img"] = Image.frombytes("RGB", (_G["w"], _G["h"]), render_frame_noloop(st0))
    return _G["first_img"]


def render_frame_noloop(st0: FrameState) -> bytes:
    keep = _G["fx"].get("loop_from")
    _G["fx"]["loop_from"] = 9.0
    try:
        return render_frame((0, st0))
    finally:
        _G["fx"]["loop_from"] = keep


HOOK_SECONDS = 1.8              # opening question only, then the screen is clean


def _draw_hook(img: Image.Image, t: float) -> None:
    """Opening hook text: pops in, holds, fades out — keeps viewers watching."""
    hook = _G["fx"].get("hook")
    if not hook or t >= HOOK_SECONDS:
        return
    pop_in = min(1.0, t / 0.25)
    fade = 1.0 if t < HOOK_SECONDS - 0.4 else max(0.0, (HOOK_SECONDS - t) / 0.4)
    scale = 0.7 + 0.3 * (1 - (1 - pop_in) ** 3) + 0.04 * math.sin(t * 6)
    font = _font(70 * scale)
    d = ImageDraw.Draw(img)
    words, lines, cur = hook.split(), [], ""
    for w in words:                                   # wrap to ~85% of the width
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=font) > _G["w"] * 0.85 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    lines.append(cur)
    v = int(255 * fade)
    y = _G["h"] * 0.2 - (len(lines) - 1) * 40 * scale
    for line in lines:
        d.text((_G["cx"], y), line, font=font, fill=(v, v, v), anchor="mm",
               stroke_width=5, stroke_fill=(0, 0, 0))
        y += 84 * scale


def _footage_lum(idx: int) -> np.ndarray | None:
    """Current footage frame (0..1), upsampled to full size, or None."""
    fm = _G["footage"]
    if fm is None:
        return None
    fps = _G["fx"].get("fps", 60)
    i = min(int(idx * 30 / fps), fm.shape[0] - 1)
    small = np.asarray(fm[i], np.float32) * np.float32(1 / 255)
    big = np.repeat(np.repeat(small, 2, axis=0), 2, axis=1)
    h, w = _G["h"], _G["w"]
    if big.shape != (h, w):
        big = np.pad(big, ((0, max(0, h - big.shape[0])), (0, max(0, w - big.shape[1]))), mode="edge")[:h, :w]
    return big


def _draw_rings(st: FrameState, env: float, beat: float, idx: int = 0) -> np.ndarray:
    """Ring k sits at radius inner_r + (k - s_disp) * spacing. The innermost living
    ring (k == removed) is the bright border of the core and has a gap too — the
    ball breaks out through it."""
    g, sc, th = _G, _G["scene"], _G["theme"]
    theta = g["theta"]
    r = g["r"] * np.float32(1.0 / g.get("zoom", 1.0))        # beat zoom pulse
    sp = np.float32(sc.spacing)
    u = (r - sc.inner_r) / sp + np.float32(st.s_disp)
    kf = np.floor(u + 0.5)
    k = kf.astype(np.int32)
    dist = (u - kf) * sp                                   # px from ring centre line
    is_border = k == st.removed
    width = np.where(is_border, np.float32(3.2), np.float32(1.1 if CLEAN_SCENE else 1.45))
    line = np.exp(-(dist / width) ** 2)
    gap_c = np.float32(st.rot) + g["offs"][np.clip(k, 0, len(g["offs"]) - 1)]
    diff = np.abs(np.mod(theta - gap_c + np.float32(math.pi), np.float32(2 * math.pi)) - np.float32(math.pi))
    edge = np.clip((diff - np.float32(st.hw)) * r / np.float32(1.2), 0, 1)   # AA gap edge
    alive = (k >= st.removed) & (k < sc.rings)
    vis = alive * edge

    m = 0.5 + 0.5 * np.sin(kf * np.float32(0.06) + np.float32(st.t * 0.8))
    a, b, c = _palette(idx)
    col = a * (1 - m[..., None]) + b * m[..., None]

    if MUSIC_REACTIVE:          # quiet verse = dim, loud chorus = bright, every beat = flash
        bright = np.float32(0.64 + 0.34 * env + 0.32 * beat + 0.15 * st.hit_flash) * g["falloff"]
    else:
        bright = np.float32(0.72 + 0.18 * env + 0.25 * beat + 0.15 * st.hit_flash) * g["falloff"]
    # slow "breathing" dark bands travelling outward (strongest while trapped)
    band = 0.5 + 0.5 * np.sin(r * np.float32(0.0105) - np.float32(st.t * 1.7))
    depth = 0.3 if CLEAN_SCENE else 0.6                   # lighter, calmer bands on the clean look
    bright = bright * (np.float32(1.0) - np.float32(depth * (1 - 0.5 * st.open)) * band)
    # footage plays through the ring lines while escaping
    lum = _footage_lum(idx)
    f_mix = np.float32(g["fx"].get("footage_strength", 0.9) * st.open)
    if lum is not None and f_mix > 0.01:
        bright = bright * ((1 - f_mix) + f_mix * (0.05 + 1.6 * lum))
        col = col * (1 - 0.55 * f_mix) + np.float32(0.55 * f_mix)       # lean toward neutral gray
    bright = np.where(is_border, np.float32(1.35 + 0.3 * beat + 0.3 * st.hit_flash), bright)
    border_col = c * 0.2 + 0.8                                      # border ring: near white
    if CLEAN_SCENE:                                                 # …turning neon while it escapes
        neon = np.array(th.get("neon", (255, 60, 100)), np.float32) / 255
        border_col = border_col * np.float32(1 - st.open) + neon * np.float32(st.open)
    col = np.where(is_border[..., None], border_col, col)
    out = col * (line * bright * vis)[..., None]
    if lum is not None and f_mix > 0.01:
        # the picture also glows faintly between the lines, like the reference
        out += (np.float32(0.28) * f_mix * lum * lum * vis)[..., None]
    halo = np.float32(th["glow"] * 0.35 * (0.4 + 0.6 * env + 0.4 * beat)) * g["glow_base"]
    out += col * (halo * alive)[..., None]

    # shockwave: a bright ring racing outward when the ball breaks out
    if st.shock_age < 0.9:
        r_b = sc.inner_r + (st.removed - st.s_disp) * sc.spacing
        rs = np.float32(r_b + st.shock_age * 1500.0)
        wave = np.exp(-((r - rs) / np.float32(26.0)) ** 2) * np.float32(0.9 * (1 - st.shock_age / 0.9))
        out += (np.float32(0.6) + 0.4 * c) * (wave * alive)[..., None]

    # dark core inside the border ring, with "star dust" that shows while escaping
    r_border = sc.inner_r + (st.removed - st.s_disp) * sc.spacing
    if MUSIC_REACTIVE and beat > 0.04:
        # every beat sends a light wave from the core out through the rings
        age = math.log(beat) / math.log(0.82) / g["fx"].get("fps", 60)        # seconds since the beat
        rw = np.float32(r_border + 40 + age * 1600.0)
        wave = np.exp(-((r - rw) / np.float32(55.0 + age * 120)) ** 2) * np.float32(1.3 * beat)
        out *= (np.float32(1.0) + wave)[..., None]
    inside = r < np.float32(r_border - 2.5)
    out[inside] = np.array(th["core"], np.float32) / 255
    if not CLEAN_SCENE:
        out[inside & g["core_sparkle"]] += np.float32((0.1 + 0.9 * st.open) * (0.6 + 0.4 * beat))
    elif st.open > 0.02:
        # neon glow hugging the border on both sides while the ball breaks out
        neon = np.array(th.get("neon", (255, 60, 100)), np.float32) / 255
        dr = r - np.float32(r_border)
        bass = g.get("bass", 0.0) if MUSIC_REACTIVE else 0.0
        spread = np.float32(1.0 + 1.1 * bass)                     # the kick drum fattens the neon
        glow = np.exp(-(dr / (np.where(dr < 0, np.float32(7.0), np.float32(16.0)) * spread)) ** 2)
        amp = 0.75 * st.open * ((0.65 + 0.5 * bass + 0.3 * beat) if MUSIC_REACTIVE else (0.85 + 0.15 * beat))
        out += neon * (glow * np.float32(amp))[..., None]
    return out


def _draw_ripples(buf: np.ndarray, st: FrameState) -> None:
    """Light ripple running along the border wherever the ball hits the wall."""
    if not st.impacts:
        return
    g, sc = _G, _G["scene"]
    r_b = sc.inner_r + (st.removed - st.s_disp) * sc.spacing
    rr = g["ann_r"] / np.float32(g.get("zoom", 1.0))
    acc = np.zeros(len(rr), np.float32)
    for ang, age in st.impacts:
        life = 1 - age / 0.6
        da = np.abs(np.mod(g["ann_theta"] - np.float32(ang) + np.float32(math.pi), np.float32(2 * math.pi)) - np.float32(math.pi))
        spread = np.float32(0.18 + age * 1.6)
        radial = np.exp(-((rr - np.float32(r_b - 2 + age * 70)) / np.float32(5 + age * 18)) ** 2)
        acc += np.exp(-(da / spread) ** 2) * radial * np.float32(life * 1.1)
    c = g["cols"][2]
    flat = buf.reshape(-1, 3)
    flat[g["ann_idx"]] += acc[:, None] * (np.float32(0.55) + 0.45 * c)


def _draw_dust(buf: np.ndarray, st: FrameState, beat: float) -> None:
    """Twinkling dust orbiting just outside the border ring (fades in while escaping)."""
    strength = 0.25 + 0.75 * st.open
    d, g, sc = _G["dust"], _G, _G["scene"]
    r_border = sc.inner_r + (st.removed - st.s_disp) * sc.spacing
    ang = d["ang"] + d["spd"] * st.t
    rad = (r_border + 3 + d["off"] * (0.6 + 0.4 * st.open)) * g.get("zoom", 1.0)         * wall_scale(ang, sc.sides, sc.shape_phase)
    x = (g["cx"] + np.cos(ang) * rad).astype(np.int32)
    y = (g["cy"] + np.sin(ang) * rad).astype(np.int32)
    tw = (0.45 + 0.55 * np.sin(d["tw"] + st.t * 6.0) ** 2) * strength * (0.8 + 0.4 * beat)
    ok = (x >= 1) & (x < g["w"] - 2) & (y >= 1) & (y < g["h"] - 2)
    x, y, tw, size = x[ok], y[ok], tw[ok].astype(np.float32), d["size"][ok]
    val = np.stack([tw, tw, tw], axis=1) * np.float32(1.15)
    np.maximum.at(buf, (y, x), val)
    big = size > 1
    for dy, dx in ((0, 1), (1, 0), (1, 1)):
        np.maximum.at(buf, (y[big] + dy, x[big] + dx), val[big] * 0.8)


def _hue_rgb(h: float, v: float = 1.0, s: float = 0.8) -> tuple:
    return tuple(int(x * 255 * v) for x in colorsys.hsv_to_rgb(h, s, 1.0))


def _trail_color(hue: float, i: int, f: float) -> tuple:
    if BALL_STYLE == "white":                    # soft white comet tail
        v = int(255 * (0.15 + 0.85 * f * f))
        return (v, v, v)
    style = _G["fx"].get("trail", "comet")
    if style == "rainbow":
        return _hue_rgb((hue + i * 0.08) % 1.0, 0.3 + 0.7 * f, 0.9)
    if style == "fire":
        return _hue_rgb(0.02 + 0.11 * f, 0.35 + 0.65 * f, 0.95)
    if style == "glow":
        v = int(255 * (0.3 + 0.7 * f))
        return (v, v, v)
    return _hue_rgb(hue, 0.2 + 0.7 * f)


def _draw_sprites(st: FrameState) -> np.ndarray:
    """Particles, comet trail and ball on a black layer (they get bloom later)."""
    g, sc = _G, _G["scene"]
    img = Image.new("RGB", (g["w"], g["h"]))
    d = ImageDraw.Draw(img)
    cx, cy = g["cx"], g["cy"]
    th_c = g["theme"]["c"]
    z = g.get("zoom", 1.0)
    for x, y, life, size in (() if BALL_STYLE == "white" else st.particles):
        x, y = x * z, y * z
        s = size * (0.4 + 0.6 * life)
        col = tuple(int(v * life) for v in th_c)
        d.ellipse((cx + x - s, cy + y - s, cx + x + s, cy + y + s), fill=col)
    radius = st.ball_r or sc.ball_r                     # growing mode changes it every frame
    for x, y, bdir, trail in st.extra:                  # second ball: its own colour, no squash
        if math.isnan(x):
            continue
        hue2 = (st.hue + 0.5) % 1.0
        _draw_trail(d, trail, hue2, radius, z)
        if BALL_STYLE != "white":
            _draw_ball(d, x * z, y * z, radius, hue2, bdir, 1.18, 0.88, st.open, st.t + 1.0)
    _draw_trail(d, st.trail, st.hue, radius, z)
    # squash on impact (flattened along the wall normal), stretch along velocity in flight
    if st.squash > 0.05:
        axis, a_s, b_s = st.squash_ang, 1 - 0.38 * st.squash, 1 + 0.3 * st.squash
    else:
        axis, a_s, b_s = st.ball_dir, 1.18, 0.88
    if BALL_STYLE == "white":
        buf = np.asarray(img, np.float32) / 255
        for x, y, bdir, _trail in st.extra:             # other balls: same orb, no squash
            if not math.isnan(x):
                _paint_orb(buf, x * z, y * z, radius, bdir, 1.18, 0.88)
        _paint_orb(buf, st.ball[0] * z, st.ball[1] * z, radius, axis, a_s, b_s)
        return buf
    _draw_ball(d, st.ball[0] * z, st.ball[1] * z, radius, st.hue, axis, a_s, b_s, st.open, st.t)
    return np.asarray(img, np.float32) / 255


def _draw_trail(d: ImageDraw.ImageDraw, trail: tuple, hue: float, radius: float, z: float) -> None:
    cx, cy = _G["cx"], _G["cy"]
    if BALL_STYLE == "white":
        _draw_comet(d, trail[:18], radius, z)
        return
    pts = trail[:16] if BALL_STYLE == "white" else trail[:10]
    n = len(pts)
    thick = 1.9 if BALL_STYLE == "white" else (2.2 if _G["fx"].get("trail") in ("glow", "fire") else 1.7)
    for i in range(n - 1, 0, -1):
        f = 1 - i / n
        (x0, y0), (x1, y1) = (pts[i][0] * z, pts[i][1] * z), (pts[i - 1][0] * z, pts[i - 1][1] * z)
        d.line((cx + x0, cy + y0, cx + x1, cy + y1), fill=_trail_color(hue, i, f),
               width=max(2, int(radius * thick * f)))


def _draw_comet(d: ImageDraw.ImageDraw, pts: tuple, radius: float, z: float) -> None:
    """Smooth comet tail: overlapping discs along the path, shrinking and fading."""
    cx, cy = _G["cx"], _G["cy"]
    n = len(pts)
    for i in range(n - 1, 0, -1):
        (x0, y0), (x1, y1) = pts[i], pts[i - 1]
        for k in range(4):                                   # 4 discs per segment: no gaps
            q = k / 4
            f = 1 - (i - q) / n                              # 1 at the ball, 0 at the tail end
            x, y = (x0 + (x1 - x0) * q) * z, (y0 + (y1 - y0) * q) * z
            rr = radius * (0.25 + 0.65 * f)
            v = int(255 * (0.08 + 0.7 * f ** 1.6))
            d.ellipse((cx + x - rr, cy + y - rr, cx + x + rr, cy + y + rr), fill=(v, v, v))


def _paint_orb(buf: np.ndarray, bx: float, by: float, radius: float,
               axis: float, a_s: float, b_s: float) -> None:
    """Glowing orb drawn per pixel: crisp white body with an anti-aliased edge, a soft
    white halo and a wider halo tinted with the theme's neon. Swells on the beat."""
    g = _G
    px, py = g["cx"] + bx, g["cy"] + by
    pulse = np.float32(1.0 + (0.5 * g.get("beat_now", 0.0) if MUSIC_REACTIVE else 0.0))
    ext = int(radius * 4.2 * float(pulse) * 2.6) + 2         # wide halo has faded to ~0 at the edge
    x0, x1 = max(0, int(px) - ext), min(g["w"], int(px) + ext)
    y0, y1 = max(0, int(py) - ext), min(g["h"], int(py) + ext)
    if x0 >= x1 or y0 >= y1:
        return
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xs - np.float32(px), ys - np.float32(py)
    ca, sa = np.float32(math.cos(axis)), np.float32(math.sin(axis))
    u, v = (dx * ca + dy * sa) / np.float32(a_s), (-dx * sa + dy * ca) / np.float32(b_s)
    dist = np.sqrt(u * u + v * v)
    body = np.clip(np.float32(radius) - dist + 0.5, 0, 1)
    halo = np.exp(-(dist / np.float32(radius * 1.7 * pulse)) ** 2) * np.float32(0.75)
    wide = np.exp(-(dist / np.float32(radius * 4.2 * pulse)) ** 2) * np.float32(0.28)
    neon = np.array(g["theme"].get("neon", (255, 60, 100)), np.float32) / 255
    tint = neon * 0.55 + 0.45                                 # light neon, never a flat colour
    col = (body + halo)[..., None] * np.float32(1.05) + wide[..., None] * tint
    patch = buf[y0:y1, x0:x1]
    np.maximum(patch, col, out=patch)


def _draw_ball(d: ImageDraw.ImageDraw, bx: float, by: float, radius: float, hue: float,
               axis: float, a_s: float, b_s: float, openness: float, t: float) -> None:
    """Plain white glowing ball: a soft halo, then a squash/stretch white body.
    The bloom pass turns the white into a glow, so no colours or sparkles are needed."""
    cx, cy = _G["cx"], _G["cy"]
    ca, sa = math.cos(axis), math.sin(axis)
    pulse = 1.0 + (0.45 * _G.get("beat_now", 0.0) if MUSIC_REACTIVE else 0.0)   # glow swells on the beat
    for rad, v in ((radius * 2.4 * pulse, 40), (radius * 1.7 * pulse, 90), (radius * 1.25, 170), (radius, 255)):
        pts = []
        for k in range(32):
            a = k / 32 * 2 * math.pi
            ex, ey = math.cos(a) * rad * a_s, math.sin(a) * rad * b_s
            pts.append((cx + bx + ex * ca - ey * sa, cy + by + ex * sa + ey * ca))
        d.polygon(pts, fill=(v, v, v))


def _post(buf: np.ndarray, beat: float, idx: int = 0) -> np.ndarray:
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
    out = effects.dither(out, g["grain"], idx)          # no colour banding after re-encode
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
    _draw_burst(d, st.outro, sc.seed)
    out = np.asarray(img, np.float32) / 255
    flash = max(0.0, 1 - st.outro / BURST_FLASH)               # white hit the moment it reaches 0
    return out + np.float32(0.85 * flash * flash) if flash > 0 else out


BURST_SPARKS = 360
BURST_FLASH = 0.09            # outro fraction (~0.27 s) of the white flash
BURST_LIFE = 0.75             # outro fraction until the sparks have faded


def _draw_burst(d: ImageDraw.ImageDraw, outro: float, seed: int) -> None:
    """Counter hits 0 → the core explodes: an expanding shockwave ring and sparks
    flying out in the finale colours (they slow down like real debris)."""
    if outro >= BURST_LIFE:
        return
    g, sc = _G, _G["scene"]
    cx, cy, r0 = g["cx"], g["cy"], sc.inner_r
    life = outro / BURST_LIFE
    fade = (1 - life) ** 1.5
    # shockwave
    rad = r0 + 1100 * (1 - (1 - min(1.0, outro / 0.35)) ** 3)
    width = max(2, int(26 * (1 - min(1.0, outro / 0.35))))
    v = int(255 * max(0.0, 1 - outro / 0.35))
    if v > 4:
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=(v, v, v), width=width)
    # sparks (same random set every frame → smooth motion)
    rng = np.random.default_rng(seed + 99)
    ang = rng.uniform(0, 2 * math.pi, BURST_SPARKS)
    spd = rng.gamma(2.0, 330.0, BURST_SPARKS)
    size = rng.choice([2, 2, 3, 4, 5], BURST_SPARKS)
    col = rng.integers(0, 3, BURST_SPARKS)
    travel = (1 - math.exp(-outro * 3 / 0.35)) * 1.2               # eases out: fast, then drifting
    cols = [tuple(int(255 * min(1.0, float(c) * fade + 0.25 * fade)) for c in cc) for cc in g["cols2"]]
    for a, sp, sz, ci in zip(ang, spd, size, col):
        r = r0 + sp * travel
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.ellipse((x - sz, y - sz, x + sz, y + sz), fill=cols[ci])


def save_thumbnail(frame_bytes: bytes, w: int, h: int, path: Path) -> None:
    Image.frombytes("RGB", (w, h), frame_bytes).save(path, quality=92)
