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
import footage
import look
from sim import COUNTDOWN, FrameState, Scene, shape_norm, wall_scale

# fill = ring colour, trap = border light while the ball is inside, neon = while it escapes
THEMES = {
    "aurora": {"a": (40, 230, 190), "b": (170, 100, 255), "c": (70, 150, 255), "glow": 0.22, "core": (8, 12, 28),
               "fill": (22, 120, 125), "trap": (255, 150, 50), "neon": (255, 45, 100)},
    "gold":   {"a": (255, 185, 70), "b": (255, 130, 35), "c": (255, 235, 175), "glow": 0.8, "core": (22, 14, 6),
               "fill": (165, 95, 22), "trap": (110, 190, 255), "neon": (255, 50, 50)},
    "mono":   {"a": (235, 235, 245), "b": (190, 170, 220), "c": (150, 200, 190), "glow": 0.12, "core": (6, 8, 8),
               "fill": (88, 90, 125), "trap": (255, 150, 55), "neon": (255, 45, 95)},
    "sunset": {"a": (255, 90, 140), "b": (255, 170, 60), "c": (150, 80, 255), "glow": 0.4, "core": (20, 6, 16),
               "fill": (165, 42, 92), "trap": (255, 175, 70), "neon": (70, 220, 255)},
    "neon":   {"a": (0, 240, 255), "b": (255, 40, 200), "c": (120, 255, 120), "glow": 0.3, "core": (6, 4, 16),
               "fill": (82, 42, 165), "trap": (255, 70, 190), "neon": (40, 235, 255)},
    "ice":    {"a": (210, 240, 255), "b": (90, 170, 255), "c": (255, 255, 255), "glow": 0.35, "core": (4, 10, 20),
               "fill": (32, 88, 165), "trap": (255, 155, 60), "neon": (255, 55, 130)},
    "ember":  {"a": (255, 70, 40), "b": (255, 160, 60), "c": (255, 220, 120), "glow": 0.55, "core": (18, 4, 2),
               "fill": (155, 38, 24), "trap": (255, 190, 80), "neon": (255, 235, 200)},
}
FONT_CANDIDATES = [
    str(Path(__file__).with_name("fonts") / "counter.ttf"),          # bundled font (optional)
    "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",  # Windows
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",    # GitHub Actions: same shapes as Arial
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",            # Linux / GitHub Actions
    "DejaVuSans-Bold.ttf",
]
BLOOM_SCALE = 4
MUSIC_REACTIVE = True     # beat waves, bass-driven neon and ball glow, loudness-driven brightness
CLEAN_SCENE = True        # no speed lines, dust, star dust or shake: smooth like the top reels
SHOW_PROGRESS = False     # thin bar at the top
SHOW_HOOK = True          # question at the top, from the first frame on: every million-view ball Short has one
BLOOM_FROM = 0.85         # only the ball and the border glow; the filled rings stay crisp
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
        stars=look.make_stars(h, w, scene.seed),
        tear_l=look.ragged_edges(len(scene.offsets), np.random.default_rng(scene.seed + 11)),
        tear_r=look.ragged_edges(len(scene.offsets), np.random.default_rng(scene.seed + 12)),
        grain=effects.make_grain(h, w, scene.seed),
        fonts={}, base_theme=th,
        zones=look.make_zones(th, scene.rings, max(0, len(scene.offsets) - scene.rings)),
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
    _G.update(beat_now=beat, bass=bass,
              theme={**_G["base_theme"], "neon": look.zone_neon(_G["zones"], min(st.s_disp, _G["scene"].rings - 1))})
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
        _draw_dust(buf, st, beat)
        buf = np.maximum(buf, _draw_sprites(st))
        if not CLEAN_SCENE:
            _add_speed_lines(buf, st, idx)
        text = str(max(0, _G["scene"].rings - st.removed))
        shake = 0.0 if CLEAN_SCENE else 9.0 * max(0.0, 1 - st.shock_age / 0.3)  # breakout shake
        if shake > 0.6:
            rng = np.random.default_rng(idx)
            buf = np.roll(buf, (int(rng.uniform(-shake, shake)), int(rng.uniform(-shake, shake))), axis=(0, 1))
        if not CLEAN_SCENE:                       # no RGB split / white flash on the clean look
            buf = effects.impact_punch(buf, effects.punch_amount(st.shock_age))
    buf = _post(buf, beat, idx)
    img = Image.fromarray(buf, "RGB")
    _draw_overlays(img, st, idx)
    if text:
        pop = max(0.0, 1 - st.shock_age / 0.35) + 0.07 * beat        # counter "pops" on breakouts
        if st.outro >= 0:
            pop = 1.6 * max(0.0, 1 - st.outro / 0.25)                 # "0" slams in with the burst
        left = _G["scene"].rings - st.removed
        size = COUNTDOWN_TEXT if st.outro < 0 and left <= COUNTDOWN else 1.0   # 5 4 3 2 1 fill the core
        pop += look.zone_kick(_G["zones"], st.s_disp, _G["scene"].rings)
        scene_only = img.copy()
        ImageDraw.Draw(img).text((_G["cx"], _G["cy"]), text, font=_font(120 * size * (1 + 0.22 * pop)),
                                 fill=(240, 240, 244), anchor="mm")
        _ball_over_text(img, scene_only, st)
    if SHOW_HOOK:
        _draw_hook(img, st)
    # seamless loop: the last moments dissolve into the very first frame
    loop = _G["fx"].get("loop_from", 2.0)
    if st.outro >= loop:
        a = _smooth((st.outro - loop) / max(1e-6, 1 - loop))
        img = Image.blend(img, _first_frame(), a)
    return img.tobytes()


COUNTDOWN_TEXT = 2.1          # the last numbers are this much bigger
BALL_CLEAR = 2.3              # ball radii kept free of the number, so the ball is never lost in it


def _ball_over_text(img: Image.Image, scene_only: Image.Image, st: FrameState) -> None:
    """Put the ball and its glow back in front of the number."""
    z = _G.get("zoom", 1.0)
    radius = st.ball_r or _G["scene"].ball_r
    for x, y in [st.ball[:2]] + [e[:2] for e in st.extra]:
        if math.isnan(x) or st.outro >= 0:
            continue
        r = int(radius * BALL_CLEAR) + 8
        x0, y0 = int(_G["cx"] + x * z) - r, int(_G["cy"] + y * z) - r
        ys, xs = np.mgrid[0: 2 * r, 0: 2 * r]
        dist = np.hypot(xs - r, ys - r)
        mask = np.clip((radius * BALL_CLEAR - dist) / 7 + 0.5, 0, 1) * 255
        img.paste(scene_only.crop((x0, y0, x0 + 2 * r, y0 + 2 * r)), (x0, y0),
                  Image.fromarray(mask.astype(np.uint8)))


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
    if SHOW_PROGRESS and st.outro < 0:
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


HOOK_Y, HOOK_SIZE, HOOK_WIDTH = 0.155, 76, 0.84      # clear of the apps' own buttons
REQUEST_Y = 0.72


def _wrap(d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: float) -> list[str]:
    lines = [""]
    for word in text.split():
        trial = f"{lines[-1]} {word}".strip()
        if lines[-1] and d.textlength(trial, font=font) > width:
            lines.append(word)
        else:
            lines[-1] = trial
    return lines


def _draw_block(img: Image.Image, text: str, y: float, size: int, fill: tuple) -> None:
    """Centred bold text with a black outline, at most three lines."""
    d = ImageDraw.Draw(img)
    font = _font(size)
    width = img.width * HOOK_WIDTH
    count = len(_wrap(d, text, font, width))
    while len(_wrap(d, text, font, width * 0.94)) == count and width > 100:
        width *= 0.94                                     # even lines: no single word left alone
    lines = _wrap(d, text, font, width)[:3]
    for i, line in enumerate(lines):
        d.text((img.width / 2, y + (i - (len(lines) - 1) / 2) * size * 1.14), line, font=font, fill=fill,
               anchor="mm", stroke_width=max(3, size // 11), stroke_fill=(0, 0, 0))


def _draw_hook(img: Image.Image, st: FrameState) -> None:
    """The question stays until the countdown; then its answer, the song's name, takes its place."""
    fx, h = _G["fx"], img.height
    hook, answer = fx.get("hook"), fx.get("answer")
    ending = st.outro >= 0 or _G["scene"].rings - st.removed <= COUNTDOWN
    if st.outro >= fx.get("loop_from", 2.0):
        return                                            # the first frame, with the question, fades in
    if answer and ending:
        neon = tuple(int(90 + 0.65 * v) for v in _G["theme"]["neon"])
        _draw_block(img, answer, h * HOOK_Y, HOOK_SIZE - 12, neon)
    elif hook:
        _draw_block(img, hook, h * HOOK_Y, HOOK_SIZE, (255, 255, 255))
    if fx.get("requested"):
        _draw_block(img, "REQUESTED IN THE COMMENTS", h * REQUEST_Y, 44, (255, 255, 255))


def _footage_picture(idx: int) -> np.ndarray | None:
    """Current colour scene (h, w, 3) 0..1 at full size, or None."""
    fm = _G["footage"]
    if fm is None:
        return None
    i = min(int(idx * footage.FOOT_FPS / _G["fx"].get("fps", 60)), fm.shape[0] - 1)
    img = Image.fromarray(np.asarray(fm[i])).resize((_G["w"], _G["h"]), Image.BILINEAR)
    return np.asarray(img, np.float32) * np.float32(1 / 255)


def _draw_rings(st: FrameState, env: float, beat: float, idx: int = 0) -> np.ndarray:
    mix = float(_G["fx"].get("footage_strength", 0.9) * _smooth(st.open))
    return look.draw_rings(_G, st, env, beat, _footage_picture(idx) if mix > 0.01 else None, mix)


def _draw_ripples(buf: np.ndarray, st: FrameState) -> None:
    """Light ripple running along the border wherever the ball hits the wall."""
    if not st.impacts:
        return
    g, sc = _G, _G["scene"]
    r_b = sc.inner_r
    rr = g["ann_r"] / np.float32(g.get("zoom", 1.0))
    acc = np.zeros(len(rr), np.float32)
    for ang, age in st.impacts:
        life = 1 - age / 0.6
        da = np.abs(np.mod(g["ann_theta"] - np.float32(ang) + np.float32(math.pi), np.float32(2 * math.pi)) - np.float32(math.pi))
        spread = np.float32(0.18 + age * 1.6)
        radial = np.exp(-((rr - np.float32(r_b - 2 + age * 70)) / np.float32(5 + age * 18)) ** 2)
        acc += np.exp(-(da / spread) ** 2) * radial * np.float32(life * 1.1)
    c = look.rim_colour(g["theme"], st.open)
    flat = buf.reshape(-1, 3)
    flat[g["ann_idx"]] += acc[:, None] * (np.float32(0.15) + 0.6 * c)


def _draw_dust(buf: np.ndarray, st: FrameState, beat: float) -> None:
    """Twinkling dust orbiting just outside the border ring (fades in while escaping)."""
    strength = 0.9 * st.open
    if strength < 0.02:
        return
    d, g, sc = _G["dust"], _G, _G["scene"]
    r_border = sc.inner_r
    ang = d["ang"] + d["spd"] * st.t
    rad = (r_border + 3 + d["off"] * (0.6 + 0.4 * st.open)) * g.get("zoom", 1.0)         * wall_scale(ang, sc.sides, sc.shape_phase)
    x = (g["cx"] + np.cos(ang) * rad).astype(np.int32)
    y = (g["cy"] + np.sin(ang) * rad).astype(np.int32)
    tw = (0.45 + 0.55 * np.sin(d["tw"] + st.t * 6.0) ** 2) * strength * (0.8 + 0.4 * beat)
    ok = (x >= 1) & (x < g["w"] - 2) & (y >= 1) & (y < g["h"] - 2)
    x, y, tw, size = x[ok], y[ok], tw[ok].astype(np.float32), d["size"][ok]
    val = tw[:, None] * (look.rim_colour(g["theme"], st.open) * 0.75 + np.float32(0.25))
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
    if BALL_STYLE != "white":
        _draw_trail(d, st.trail, st.hue, radius, z)
    # squash on impact (flattened along the wall normal), stretch along velocity in flight
    if st.squash > 0.05:
        axis, a_s, b_s = st.squash_ang, 1 - 0.38 * st.squash, 1 + 0.3 * st.squash
    else:
        axis, a_s, b_s = st.ball_dir, 1.18, 0.88
    if BALL_STYLE == "white":
        buf = np.asarray(img, np.float32) / 255 * (look.rim_colour(g["theme"], 1.0) * 0.6 + np.float32(0.4))
        if st.open > 0.05 and st.shock_age < 9 and st.outro < 0:
            _paint_escape_tail(buf, st, radius, z)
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
        return                                        # no tail while it is trapped
    pts = trail[:16] if BALL_STYLE == "white" else trail[:10]
    n = len(pts)
    thick = 1.9 if BALL_STYLE == "white" else (2.2 if _G["fx"].get("trail") in ("glow", "fire") else 1.7)
    for i in range(n - 1, 0, -1):
        f = 1 - i / n
        (x0, y0), (x1, y1) = (pts[i][0] * z, pts[i][1] * z), (pts[i - 1][0] * z, pts[i - 1][1] * z)
        d.line((cx + x0, cy + y0, cx + x1, cy + y1), fill=_trail_color(hue, i, f),
               width=max(2, int(radius * thick * f)))


def _draw_comet(d: ImageDraw.ImageDraw, pts: tuple, radius: float, z: float, strength: float = 1.0) -> None:
    """Smooth comet tail: overlapping discs along the path, shrinking and fading."""
    cx, cy = _G["cx"], _G["cy"]
    n = len(pts)
    for i in range(n - 1, 0, -1):
        (x0, y0), (x1, y1) = pts[i], pts[i - 1]
        for k in range(4):                                   # 4 discs per segment: no gaps
            q = k / 4
            f = 1 - (i - q) / n                              # 1 at the ball, 0 at the tail end
            x, y = (x0 + (x1 - x0) * q) * z, (y0 + (y1 - y0) * q) * z
            rr = radius * (0.04 + 0.82 * f)
            v = int(255 * strength * min(1.0, 1.15 * f ** 1.2))
            d.ellipse((cx + x - rr, cy + y - rr, cx + x + rr, cy + y + rr), fill=(v, v, v))


TAIL_PX = 150.0


def _paint_escape_tail(buf: np.ndarray, st: FrameState, radius: float, z: float) -> None:
    """The ball rides on the border while the rings rush inward past it: a smooth flame
    points back to the core, drawn per pixel so it has no steps."""
    g = _G
    bx, by = st.ball
    dist = max(1.0, math.hypot(bx, by))
    ux, uy = bx / dist, by / dist
    length = TAIL_PX * st.open * (1 + 0.10 * math.sin(st.t * 23))
    px, py, ext = g["cx"] + bx * z, g["cy"] + by * z, int(TAIL_PX * 1.15 + radius * 2)
    x0, x1 = max(0, int(px) - ext), min(g["w"], int(px) + ext)
    y0, y1 = max(0, int(py) - ext), min(g["h"], int(py) + ext)
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xs - np.float32(px), ys - np.float32(py)
    q = -(dx * np.float32(ux) + dy * np.float32(uy)) / np.float32(length)       # 0 at the ball, 1 at the tip
    side = np.abs(dy * np.float32(ux) - dx * np.float32(uy) + np.sin(q * 7 - np.float32(st.t * 16)) * q * 5)
    width = np.float32(radius * 0.95) * np.clip(1 - q, 0, 1) ** np.float32(0.8)
    fade = np.clip(1 - q, 0, 1) ** np.float32(1.4) * (q > -0.05)
    core = np.exp(-(side / np.maximum(width * np.float32(0.62), np.float32(0.8))) ** 2) * fade
    glow = np.exp(-(side / np.maximum(width * np.float32(1.9), np.float32(2.0))) ** 2) * fade * np.float32(0.4)
    neon = np.array(g["theme"]["neon"], np.float32) / 255
    patch = buf[y0:y1, x0:x1]
    np.maximum(patch, core[..., None] * (neon * np.float32(0.45) + np.float32(0.55)) + glow[..., None] * neon, out=patch)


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
    hot = np.clip(1.25 - dist / np.float32(radius), 0, 1)[..., None]    # white centre, coloured edge
    skin = tint * (1 - hot) + hot
    col = (body[..., None] * skin + halo[..., None] * tint) * np.float32(1.05) + wide[..., None] * neon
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
    bright = np.clip(small - BLOOM_FROM, 0, None)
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
    """Free at last: the border bursts into sparks over the stars, one thin ring runs
    outwards and a soft breathing circle stays around the 0."""
    g, sc = _G, _G["scene"]
    img = Image.new("RGB", (g["w"], g["h"]))
    _draw_burst(ImageDraw.Draw(img), st.outro, sc.seed)
    out = np.asarray(img, np.float32) / 255
    neon = look.rim_colour(g["theme"], 1.0)
    bass = float(np.mean(g["audio"]["spectrum"][j][:3]))
    fade = np.float32(1.0 if st.outro < 0.55 else max(0.0, 1 - (st.outro - 0.55) / 0.45))
    rad = np.float32(sc.inner_r * (1 - 0.3 * _smooth(st.outro / 0.4)) * (1 + 0.04 * bass))
    dr = g["r"] - rad
    glow = np.exp(-np.abs(dr) / np.float32(26 + 30 * bass)) * np.float32(0.55) + np.exp(-(dr / 2.6) ** 2)
    out += (neon * np.float32(0.75) + np.float32(0.25)) * (glow * fade)[..., None]
    out = np.maximum(out, (look.starfield(g, st.t) * (dr > 0))[..., None])
    flash = max(0.0, 1 - st.outro / BURST_FLASH)               # light hit the moment it reaches 0
    return out + neon * np.float32(0.35 * flash * flash) if flash > 0 else out


BURST_SPARKS = 360
BURST_FLASH = 0.18            # outro fraction (~0.25 s) of the white flash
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
    width = max(2, int(12 * (1 - min(1.0, outro / 0.35))))
    v = int(255 * max(0.0, 1 - outro / 0.35))
    if v > 4:
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=tuple(int(v * q) for q in look.rim_colour(g["theme"], 1.0)), width=width)
    # sparks (same random set every frame → smooth motion)
    rng = np.random.default_rng(seed + 99)
    ang = rng.uniform(0, 2 * math.pi, BURST_SPARKS)
    spd = rng.gamma(2.0, 330.0, BURST_SPARKS)
    size = rng.choice([2, 2, 3, 4, 5], BURST_SPARKS)
    col = rng.integers(0, 3, BURST_SPARKS)
    travel = (1 - math.exp(-outro * 3 / 0.35)) * 1.2               # eases out: fast, then drifting
    cols = [tuple(int(255 * min(1.0, float(c) * fade + 0.25 * fade)) for c in cc) for cc in (look.rim_colour(g["theme"], 0.0), look.rim_colour(g["theme"], 1.0), np.ones(3))]
    for a, sp, sz, ci in zip(ang, spd, size, col):
        r = r0 + sp * travel
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.ellipse((x - sz, y - sz, x + sz, y + sz), fill=cols[ci])


def save_thumbnail(frame_bytes: bytes, w: int, h: int, path: Path) -> None:
    Image.frombytes("RGB", (w, h), frame_bytes).save(path, quality=92)
