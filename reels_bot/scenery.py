"""Small painted night scenes shown inside the rings while the ball escapes: city lights,
sunset sea, mountains, bokeh, aurora. Drawn by the bot itself, so no film clip is copied.
Every scene uses the video's own theme colours."""
import math

import numpy as np
from scipy.ndimage import gaussian_filter1d

KINDS = ("city", "sea", "bokeh", "mountains", "aurora")


def _mix(a: np.ndarray, b: np.ndarray, t: np.ndarray) -> np.ndarray:
    return a + (b - a) * t[..., None]


def _ridge(w: int, rng: np.random.Generator, rough: float) -> np.ndarray:
    """Smooth random skyline height, 0..1, twice the picture's width (it slides)."""
    y = gaussian_filter1d(rng.normal(0, 1, w * 2), rough, mode="wrap")
    return (y - y.min()) / max(1e-6, float(np.ptp(y)))


class Painter:
    """One scene with its own random layout; paint(t) returns (h, w, 3) floats 0..1."""

    def __init__(self, kind: str, h: int, w: int, colours: tuple, seed: int):
        self.kind, self.h, self.w = kind, h, w
        self.rng = np.random.default_rng(seed)
        self.deep, self.warm, self.cool = (np.asarray(c, np.float32) / 255 for c in colours)
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        self.y, self.x = ys / h, xs / w
        self.dir = float(self.rng.choice([-1, 1]))
        getattr(self, f"_init_{kind}")()

    def paint(self, t: float) -> np.ndarray:
        return np.clip(getattr(self, f"_paint_{self.kind}")(t), 0, 1).astype(np.float32)

    def _sky(self, low: float) -> np.ndarray:
        return _mix(self.deep * 0.55, self.warm * 0.95, np.clip(self.y / low, 0, 1) ** 1.8)

    def _disc(self, cx: float, cy: float, r: float, soft: float) -> np.ndarray:
        d = np.hypot((self.x - cx) * self.w, (self.y - cy) * self.h) / self.w
        return np.clip((r - d) / soft + 0.5, 0, 1)

    # -------------------------------------------------------------- city at night
    def _init_city(self) -> None:
        self.layers = []
        for depth, (top, bw) in enumerate(((0.34, 16), (0.48, 26))):
            n = self.w * 2 // bw + 1
            tops = np.repeat(top + self.rng.uniform(0, 0.24, n), bw)[: self.w * 2]
            lit = self.rng.random((self.h // 6 + 1, self.w * 2 // 5 + 1)) < (0.32 + 0.12 * depth)
            self.layers.append((tops, lit))

    def _paint_city(self, t: float) -> np.ndarray:
        out = self._sky(0.6)
        row, col = np.arange(self.h), np.arange(self.w)
        for depth, (tops, lit) in enumerate(self.layers):
            at = (col + int(self.w * 0.5 + self.dir * t * (9 + 12 * depth))) % (self.w * 2)
            wall = self.y > tops[at][None, :]
            window = lit[row // 6][:, at // 5] & ((row % 6 > 1)[:, None]) & ((at % 5 > 1)[None, :])
            body = np.where(window[..., None], self.warm * 0.6 + 0.4, self.deep * (0.34 - 0.16 * depth))
            out = np.where(wall[..., None], body, out)
        return out

    # -------------------------------------------------------------- sunset sea
    def _init_sea(self) -> None:
        self.sun = float(self.rng.uniform(0.3, 0.7))
        self.phase = self.rng.uniform(0, 6.28, self.h).astype(np.float32)

    def _paint_sea(self, t: float) -> np.ndarray:
        horizon = 0.5
        out = self._sky(horizon)
        out = _mix(out, self.warm * 0.3 + 0.7, self._disc(self.sun, 0.4 + 0.012 * t, 0.17, 0.02))
        depth = np.clip((self.y - horizon) / (1 - horizon), 0, 1)
        wave = np.sin(self.phase[:, None] + self.x * (34 - 20 * depth) + t * (2.2 + depth * 2) * self.dir)
        path = np.exp(-((self.x - self.sun) / (0.08 + 0.34 * depth)) ** 2)
        water = _mix(self.warm * 0.55, self.deep * 0.5, depth ** 0.6)
        water = water + (self.warm * 0.5 + 0.5) * (np.clip(wave, 0, 1) * path * 0.85)[..., None]
        return np.where((self.y > horizon)[..., None], water, out)

    # -------------------------------------------------------------- out-of-focus lights
    def _init_bokeh(self) -> None:
        n = 34
        self.spots = np.stack([self.rng.uniform(-0.1, 1.1, n), self.rng.uniform(0, 1, n),
                               self.rng.uniform(0.04, 0.15, n), self.rng.uniform(0.35, 0.95, n),
                               self.rng.uniform(0, 1, n), self.rng.uniform(0, 6.28, n)], 1)

    def _paint_bokeh(self, t: float) -> np.ndarray:
        out = _mix(self.deep * 0.35, self.deep * 0.9, self.y)
        for x, y, r, v, hue, ph in self.spots:
            c = self.warm * hue + self.cool * (1 - hue)
            cx, cy, m = x + self.dir * 0.05 * t * r * 8, y + 0.02 * math.sin(t + ph), r + 0.02
            box = np.s_[max(0, int(cy * self.h - m * self.w)): max(0, int(cy * self.h + m * self.w) + 1),
                        max(0, int((cx - m) * self.w)): max(0, int((cx + m) * self.w) + 1)]
            d = np.hypot((self.x[box] - cx) * self.w, (self.y[box] - cy) * self.h) / self.w
            spot = np.clip((r - d) / 0.012 + 0.5, 0, 1)            # only the light's own square is painted
            out[box] += c * (spot * v * (0.75 + 0.25 * math.sin(2 * t + ph)) * 0.8)[..., None]
        return out

    # -------------------------------------------------------------- mountains and moon
    def _init_mountains(self) -> None:
        self.moon = float(self.rng.uniform(0.25, 0.75))
        self.ridges = [_ridge(self.w, self.rng, s) for s in (26, 16, 9)]

    def _paint_mountains(self, t: float) -> np.ndarray:
        out = self._sky(0.7)
        glow = np.exp(-(np.hypot((self.x - self.moon) * self.w, (self.y - 0.24) * self.h) / self.w / 0.3) ** 2)
        out = out + self.cool * (glow * 0.45)[..., None]
        out = _mix(out, np.full(3, 0.96, np.float32), self._disc(self.moon, 0.24, 0.1, 0.015))
        for i, ridge in enumerate(self.ridges):
            at = (np.arange(self.w) + int(self.w * 0.5 + self.dir * t * (4 + 7 * i))) % (self.w * 2)
            top = 0.4 + 0.15 * i + 0.17 * (1 - ridge[at])
            mist = np.clip((self.y - top[None, :]) / 0.3, 0, 1)
            body = _mix(self.deep * (0.75 - 0.25 * i), self.warm * (0.6 - 0.15 * i), mist)
            out = np.where((self.y > top[None, :])[..., None], body, out)
        return out

    # -------------------------------------------------------------- northern lights
    def _init_aurora(self) -> None:
        self.bands = self.rng.uniform(0, 6.28, (3, 3))

    def _paint_aurora(self, t: float) -> np.ndarray:
        out = _mix(self.deep * 0.25, self.deep * 0.8, self.y)
        for i, (a, b, c) in enumerate(self.bands):
            base = 0.42 + 0.14 * i + 0.09 * np.sin(self.x * 5 + a + t * 0.8) + 0.04 * np.sin(self.x * 13 + b - t)
            up = np.clip(base - self.y, 0, 1)
            rays = 0.6 + 0.4 * np.sin(self.x * 60 + c + 5 * np.sin(self.x * 7 + t))
            light = np.exp(-up / 0.17) * (self.y < base) * rays
            out = out + (self.cool if i % 2 else self.warm) * (light * 0.95)[..., None]
        return out
