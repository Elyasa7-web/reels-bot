"""The clean "torn rings over a starry sky" look (2026-12-21).

  ragged_edges - how far every ring is torn back beyond the ball's real gap
  make_stars   - static star field seen through the torn part
  draw_rings   - the ring field: one filled colour, light near the core

The tear is only ever ADDED to the physical gap, so the ball never crosses a ring
that is still visible. The border circle is always drawn closed: the ball bounces
off it while trapped and slips through it while escaping.
"""
from __future__ import annotations

import colorsys
import math

import numpy as np

TEAR_RANGE = (0.02, 0.34)     # rad added to one side of the gap
BLOCK_SHORT, BLOCK_LONG = (4, 12), (14, 40)      # rings per torn "flake"
JUMP_CHANCE = 0.45            # a flake ends in a clean step instead of flowing on
STRAND_CHANCE = 0.10          # 1-3 rings that stick out into the hole
STARS = 3000


def ragged_edges(n: int, rng: np.random.Generator) -> np.ndarray:
    """(n,) radians >= 0: slow ramps, sudden steps, loose strands and fine jitter."""
    out = np.zeros(n, np.float32)
    i, level = 0, rng.uniform(0.05, 0.25)
    while i < n:
        lo, hi = BLOCK_SHORT if rng.random() < 0.5 else BLOCK_LONG
        size = min(int(rng.integers(lo, hi)), n - i)
        target = rng.uniform(*TEAR_RANGE)
        out[i: i + size] = level + (target - level) * np.linspace(0, 1, size) ** rng.uniform(0.6, 1.8)
        i += size
        level = rng.uniform(*TEAR_RANGE) if rng.random() < JUMP_CHANCE else target
    out += np.abs(rng.normal(0, 0.045, n)).astype(np.float32)
    for s in np.flatnonzero(rng.random(n) < STRAND_CHANCE):
        out[s: s + int(rng.integers(1, 4))] -= np.float32(rng.uniform(0.05, 0.18))
    return np.maximum(out, 0)


def make_stars(h: int, w: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Two grayscale layers (h, w) that twinkle out of phase; a few stars are 2 px wide."""
    rng = np.random.default_rng(seed + 31)
    layers = []
    for _ in range(2):
        img = np.zeros((h, w), np.float32)
        n = STARS // 2
        y, x = rng.integers(0, h - 1, n), rng.integers(0, w - 1, n)
        v = (0.22 + 0.78 * rng.random(n) ** 2.2).astype(np.float32)
        img[y, x] = v
        big = rng.random(n) < 0.22
        for dy, dx in ((0, 1), (1, 0), (1, 1)):
            img[y[big] + dy, x[big] + dx] = v[big] * 0.8
        layers.append(img)
    return layers[0], layers[1]


def starfield(g: dict, t: float) -> np.ndarray:
    a, b = g["stars"]
    return (a * np.float32(0.75 + 0.25 * math.sin(t * 2.0))
            + b * np.float32(0.75 + 0.25 * math.sin(t * 2.7 + 2.0)))


def rim_colour(theme: dict, open_: float) -> np.ndarray:
    """Border light: the warm "trapped" colour turns into the neon while escaping."""
    trap, neon = (np.array(theme[k], np.float32) / 255 for k in ("trap", "neon"))
    return trap * np.float32(1 - open_) + neon * np.float32(open_)


def add_rim(out: np.ndarray, g: dict, dr: np.ndarray, st_open: float, beat: float, bass: float) -> None:
    """Glowing border circle; dr = distance from it in px (negative = inside the core)."""
    rim = rim_colour(g["theme"], st_open)
    inner_w = 34.0 * (1 - st_open) + 11.0 * st_open       # trapped: the light fills the core's edge
    outer_w = 34.0 * (1 - st_open) + 20.0 * st_open
    pulse = 0.55 + 0.35 * beat + 0.3 * bass
    d = np.abs(dr)
    glow = np.where(dr < 0, np.exp(-d / np.float32(inner_w)), np.exp(-d / np.float32(outer_w * (1 + 0.6 * bass))))
    haze = np.exp(-d / np.float32(120.0)) * (dr >= 0) * np.float32(0.16)
    line = np.exp(-(dr / np.float32(2.6)) ** 2) * np.float32(0.75 + 0.2 * beat)
    out += rim * ((glow * np.float32(pulse) + haze + line)[..., None])


ZONE_RINGS = 130              # rings per colour: the next colour is seen coming from far away
ZONE_HUE_STEP = 0.13          # hue turn from one colour to the next
SKY_GLOW_RINGS = 60           # the sky behind the last rings is never black
RING_WIDTH = 0.36             # half width of a ring, in spacings


def make_zones(theme: dict, rings: int, extra: int) -> dict:
    """Ring colours by zone: the theme's own colour first, then the hue walks on. The border
    light of a zone is its opposite colour, so the ball always stands out."""
    h, _, _ = colorsys.rgb_to_hsv(*(v / 255 for v in theme["fill"]))
    count = max(1, round(rings / ZONE_RINGS)) + 1
    hues = [(h + i * ZONE_HUE_STEP) % 1.0 for i in range(count)]
    # yellow needs more light than the other colours, or it turns into olive mud
    fills = np.array([colorsys.hsv_to_rgb(q, 0.86, 0.66 + 0.26 * math.exp(-((q - 0.14) / 0.07) ** 2)) for q in hues],
                     np.float32)
    neons = np.array([np.array(theme["neon"]) / 255 if i == 0 else colorsys.hsv_to_rgb((q + 0.45) % 1.0, 0.78, 1.0)
                      for i, q in enumerate(hues)], np.float32)
    size = max(1, math.ceil(rings / max(1, count - 1)))
    of_ring = np.minimum(np.arange(rings + extra) // size, count - 1)
    return {"size": size, "fills": fills, "neons": neons, "of_ring": of_ring}


def zone_neon(zones: dict, s_disp: float) -> tuple:
    """Border light (0..255) at this moment; glides over the last rings of a zone."""
    at = s_disp / zones["size"]
    i = min(int(at), len(zones["neons"]) - 1)
    j = min(i + 1, len(zones["neons"]) - 1)
    mix = min(1.0, max(0.0, (at - i - 0.92) / 0.08))
    return tuple(float(v) * 255 for v in zones["neons"][i] * (1 - mix) + zones["neons"][j] * mix)


def zone_kick(zones: dict, s_disp: float, rings: int) -> float:
    """1 when the ball has just broken into a new colour, 0 about 12 rings later."""
    past = s_disp % zones["size"]
    return max(0.0, 1 - past / 12) if zones["size"] <= s_disp < rings else 0.0


def draw_rings(g: dict, st, env: float, beat: float, picture: np.ndarray | None = None,
               footage_mix: float = 0.0) -> np.ndarray:
    """Ring k sits at radius inner_r + (k - s_disp) * spacing; k < removed is gone."""
    sc, th, theta = g["scene"], g["theme"], g["theta"]
    bass = float(g.get("bass", 0.0))
    r = g["r"] * np.float32(1.0 / g.get("zoom", 1.0))              # beat zoom pulse
    dr = r - np.float32(sc.inner_r)
    sp = np.float32(sc.spacing)
    u = dr / sp + np.float32(st.s_disp)
    kf = np.floor(u + 0.5)
    k = kf.astype(np.int32)
    ki = np.clip(k, 0, len(g["offs"]) - 1)

    # torn gap: own length on each side of every ring
    d = np.mod(theta - np.float32(st.rot) - g["offs"][ki] + np.float32(math.pi),
               np.float32(2 * math.pi)) - np.float32(math.pi)
    beyond = np.where(d > 0, d - g["tear_r"][ki], -d - g["tear_l"][ki]) - np.float32(st.hw)
    edge = np.clip(beyond * r / np.float32(1.2), 0, 1)             # anti-aliased end
    vis = edge * ((k >= st.removed) & (k < sc.rings) & (dr > 0))

    # every ring is a glossy tube: flat body, anti-aliased sides, a highlight on its inner side
    side = (u - kf) * sp
    line = np.clip(sp * np.float32(RING_WIDTH) - np.abs(side) + np.float32(0.6), 0, 1)
    shine = np.exp(-((side + sp * np.float32(0.12)) / (sp * np.float32(0.13))) ** 2)
    floor = np.float32(0.05 + 0.13 * st.open)
    body = floor + (1 - floor) * line * (np.float32(0.78) + np.float32(0.42) * shine)
    light = np.exp(-np.maximum(dr, 0) / np.float32(260.0)) * np.float32(0.6)
    fill = g["zones"]["fills"][g["zones"]["of_ring"][ki]]
    pale = np.minimum(fill * np.float32(1.15) + np.float32(0.36), 1)
    body = body * (np.float32(0.62) + np.float32(0.55) * np.exp(-np.maximum(dr, 0) / np.float32(520.0)))
    col = fill * (1 - light[..., None]) + pale * light[..., None]

    # trapped = dim, escaping = bright; the song moves it gently, every beat sends a soft wave
    level = (0.85 + 0.15 * st.open) * (0.86 + 0.2 * env + 0.1 * beat)
    if beat > 0.04:
        age = math.log(beat) / math.log(0.82) / g["fx"].get("fps", 60)       # seconds since the beat
        wave = np.exp(-((dr - np.float32(40 + age * 1600.0)) / np.float32(110.0 + age * 160)) ** 2)
        body = body * (1 + wave * np.float32(0.3 * beat))
    kick = zone_kick(g["zones"], st.s_disp, sc.rings)
    if kick > 0:                                                   # a new colour: one bright wave runs out
        body = body * (1 + np.float32(0.9 * kick) * np.exp(-((dr - np.float32((1 - kick) * 900)) / np.float32(150)) ** 2))
    shade = body * vis * np.float32(level)
    if picture is not None and footage_mix > 0.01:                 # the colour scene lives in the rings
        col = col * np.float32(1 - footage_mix) + (picture * np.float32(1.25)) * np.float32(footage_mix)
    out = col * shade[..., None]

    out += (starfield(g, st.t) * (1 - vis))[..., None]             # sky behind the torn part
    left = sc.rings - st.s_disp
    if left < SKY_GLOW_RINGS:                                      # few rings left: the sky lights up
        glow = np.exp(-np.maximum(dr, 0) / np.float32(620.0)) * np.float32((1 - left / SKY_GLOW_RINGS) * (0.34 + 0.3 * beat))
        out += (np.array(th["neon"], np.float32) / 255) * (glow * (1 - vis))[..., None]
    out[dr < 0] = np.array(th["core"], np.float32) / 255 * np.float32(0.6)
    add_rim(out, g, dr, st.open, beat, bass)
    return out
