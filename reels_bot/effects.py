"""Extra 'edit' effects layered on top of the ring renderer:

  impact_punch   - RGB split (chromatic aberration) + white flash on every breakout
  speed_lines    - anime-style radial streaks while the ball is escaping
  progress_bar   - thin bar at the top: how close the ball is to freedom
  finale_text    - "LAST 100!" countdown in the finale, "ESCAPED!" at the end
  dither         - fine grain so glows/vignette survive platform re-encoding
                   without colour banding

All functions are pure helpers: they take the frame and the numbers they need.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

PUNCH_SECONDS = 0.32          # how long the breakout RGB split / flash lasts
SPLIT_PX = 14                 # max colour-channel offset
FLASH = 0.32                  # max white flash on breakout
SPEED_LINES = 46
GRAIN = 1.6 / 255             # ±1.6 levels of noise (invisible, kills banding)
COUNTDOWN_FRAC = 0.25         # finale caption shows for the last 25% of all rings


def punch_amount(shock_age: float) -> float:
    """1 right at a breakout, easing to 0 after PUNCH_SECONDS."""
    x = 1.0 - shock_age / PUNCH_SECONDS
    return max(0.0, x) ** 2


def impact_punch(buf: np.ndarray, amount: float) -> np.ndarray:
    """Float frame (0..1+) → split red/blue sideways and flash toward white."""
    if amount <= 0.01:
        return buf
    s = int(round(SPLIT_PX * amount))
    out = buf.copy()
    if s:
        out[..., 0] = np.roll(buf[..., 0], s, axis=1)
        out[..., 2] = np.roll(buf[..., 2], -s, axis=1)
    return out + np.float32(FLASH * amount)


def speed_lines(w: int, h: int, r0: float, strength: float, seed: int) -> np.ndarray | None:
    """Radial streaks from just outside the rings to the screen edge."""
    if strength <= 0.05:
        return None
    rng = np.random.default_rng(seed)
    img = Image.new("L", (w, h))
    d = ImageDraw.Draw(img)
    cx, cy, far = w / 2, h / 2, math.hypot(w, h) / 2
    for _ in range(SPEED_LINES):
        a = rng.uniform(0, 2 * math.pi)
        start = r0 + rng.uniform(40, 260)
        length = rng.uniform(120, 420)
        end = min(far, start + length)
        v = int(255 * strength * rng.uniform(0.35, 0.9))
        d.line((cx + math.cos(a) * start, cy + math.sin(a) * start,
                cx + math.cos(a) * end, cy + math.sin(a) * end), fill=v, width=int(rng.integers(2, 5)))
    return np.asarray(img, np.float32)[..., None] / 255


BAR_SS = 3                    # supersampling: drawn 3x larger, scaled down = smooth edges
BAR_W, BAR_H, BAR_Y = 0.62, 16, 150
BAR_PAD = 26                  # room around the bar for the glow


def _bar_gradient(width: int, height: int, ca: tuple, cb: tuple) -> Image.Image:
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :, None]
    row = np.asarray(ca, np.float32) * (1 - x) + np.asarray(cb, np.float32) * x
    return Image.fromarray(np.repeat(row, height, axis=0).clip(0, 255).astype(np.uint8), "RGB")


def progress_bar(img: Image.Image, frac: float, ca: tuple, cb: tuple | None = None, t: float = 0.0) -> None:
    """Glossy progress bar near the top: anti-aliased, two-colour gradient, soft glow
    under the filled part, a light sweep running along it and a glowing head."""
    from PIL import ImageFilter

    cb = cb or ca
    frac = min(1.0, max(0.0, frac))
    w = img.width
    bw, bh, pad, s = int(w * BAR_W), BAR_H, BAR_PAD, BAR_SS
    lw, lh = bw + 2 * pad, bh + 2 * pad
    fill = bw * frac
    r = bh * s // 2
    box = (pad * s, pad * s, (pad + bw) * s, (pad + bh) * s)

    big = Image.new("RGBA", (lw * s, lh * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle(box, radius=r, fill=(14, 14, 22, 175), outline=(255, 255, 255, 70), width=s)
    mask = Image.new("L", big.size, 0)
    if fill > 0.5:
        right = (pad + max(fill, bh)) * s
        ImageDraw.Draw(mask).rounded_rectangle((box[0], box[1], right, box[3]), radius=r, fill=255)
        grad = _bar_gradient(bw * s, bh * s, ca, cb)
        colour = Image.new("RGB", big.size)
        colour.paste(grad, (box[0], box[1]))
        # light sweep: a soft bright band gliding along the filled part
        sweep = ((t * 0.45) % 1.0) * max(fill, bh) * s + box[0]
        xs = np.arange(big.size[0], dtype=np.float32)
        band = np.exp(-((xs - sweep) / (bh * s * 2.2)) ** 2)[None, :, None] * 90
        top = np.zeros((big.size[1], 1, 1), np.float32)
        top[box[1]: box[1] + (box[3] - box[1]) // 2] = 1.0          # glossy upper half
        arr = np.asarray(colour, np.float32) + band + top * 38
        colour = Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGB")
        big.paste(colour, (0, 0), mask)
        hx, hy = right - r, (box[1] + box[3]) // 2                   # glowing head
        hr = int(bh * s * 0.78)
        d.ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill=(255, 255, 255, 255))
        ImageDraw.Draw(mask).ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill=255)
    layer = big.resize((lw, lh), Image.LANCZOS)
    if fill > 0.5:
        glow_a = mask.resize((lw, lh), Image.LANCZOS).filter(ImageFilter.GaussianBlur(7))
        glow = Image.new("RGBA", (lw, lh), tuple(int(v) for v in ca) + (0,))
        glow.putalpha(glow_a.point(lambda v: int(v * 0.85)))
        img.paste(glow, ((w - bw) // 2 - pad, BAR_Y - pad), glow)
    img.paste(layer, ((w - bw) // 2 - pad, BAR_Y - pad), layer)


def finale_label(left: int, total: int, in_finale: bool, outro: float) -> tuple[str, float] | None:
    """Text + 0..1 pop for the big caption, or None."""
    if 0 <= outro < 0.6:
        return "ESCAPED!", min(1.0, outro / 0.08)
    frac = left / max(1, total)
    if in_finale and 0 < frac <= COUNTDOWN_FRAC:
        return ("LAST ONES!" if frac <= 0.06 else "ALMOST FREE..."), 1.0
    return None


def draw_label(img: Image.Image, text: str, pop: float, font, y: float) -> None:
    d = ImageDraw.Draw(img)
    v = int(255 * min(1.0, pop))
    d.text((img.width / 2, y), text, font=font, fill=(v, v, v), anchor="mm",
           stroke_width=6, stroke_fill=(0, 0, 0))


def make_grain(h: int, w: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (rng.random((h, w, 1), np.float32) - np.float32(0.5)) * np.float32(2 * GRAIN)


def dither(buf: np.ndarray, grain: np.ndarray, idx: int) -> np.ndarray:
    """Add grain (shifted every frame so it never looks like a fixed pattern)."""
    shift = (idx * 397) % grain.shape[0], (idx * 211) % grain.shape[1]
    return buf + np.roll(grain, shift, axis=(0, 1))
