"""Footage layer: a moving colour picture that shows *through* the rings while the
ball is escaping (like the reference reels). Uses the user's B-roll clips from
broll/ or free stock clips, in random order; with no clips the bot paints its own scenes
(scenery.py). The picture changes on the beat (`cuts`).

The frames are written once to a raw uint8 file (1/3 resolution, 20 fps, RGB) that the
render workers memory-map, so nothing big is copied between processes.
"""
import logging
import random
import subprocess
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter

import scenery

log = logging.getLogger("reels_bot")
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
FOOT_FPS = 20
SCALE = 3          # stored at 1/3 resolution and upsampled at render time
FADE_FRAMES = 3    # cross-fade between two scenes


def list_clips(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in VIDEO_EXTS)


def build(clips: list[Path], seconds: float, w: int, h: int, seed: int, out: Path,
          colours: tuple, cut_times: list[float]) -> dict:
    fw, fh = w // SCALE, h // SCALE
    n = int(seconds * FOOT_FPS) + 2
    mm = np.lib.format.open_memmap(out, mode="w+", dtype=np.uint8, shape=(n, fh, fw, 3))
    cuts = sorted({round(t * FOOT_FPS) for t in cut_times})
    rnd = random.Random(seed)
    if clips:
        _from_clips(mm, clips, fw, fh, rnd, colours, cuts)
    else:
        _painted(mm, rnd, colours, cuts)
    mm.flush()
    log.info("footage: %s, %d frames (%s)", out.name, n, f"{len(clips)} clips" if clips else "painted scenes")
    return {"path": str(out), "step": None}


def _probe_duration(path: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def _from_clips(mm: np.ndarray, clips: list[Path], fw: int, fh: int, rnd: random.Random,
                colours: tuple, cuts: list[int]) -> None:
    n = mm.shape[0]
    durations = {c: _probe_duration(c) for c in clips}
    usable = [c for c, d in durations.items() if d > 1.0] or clips
    order = usable[:]
    rnd.shuffle(order)
    i, k = 0, 0
    while i < n:
        if k > n:                          # clips unreadable → paint the rest
            _painted(mm[i:], rnd, colours, [c - i for c in cuts if c > i])
            return
        clip = order[k % len(order)]
        k += 1
        seg = next((c for c in cuts if c > i), n) - i       # up to the next cut
        dur = durations.get(clip, 0.0)
        start = rnd.uniform(0, max(0.0, dur - seg / FOOT_FPS - 0.2))
        frames = _decode(clip, start, seg, fw, fh)
        if frames is None or not len(frames):
            continue
        take = min(len(frames), n - i)
        for f in range(take):
            mm[i + f] = (_soft_bottom(frames[f].astype(np.float32) / 255) * 255).astype(np.uint8)
        i += take


def _decode(clip: Path, start: float, count: int, fw: int, fh: int) -> np.ndarray | None:
    vf = (f"scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh},"
          f"fps={FOOT_FPS},eq=contrast=1.1:saturation=1.15,format=rgb24")
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.2f}", "-i", str(clip), "-frames:v", str(count),
           "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    if not raw:
        return None
    return np.frombuffer(raw, np.uint8)[: len(raw) // (fw * fh * 3) * fw * fh * 3].reshape(-1, fh, fw, 3)


def _painted(mm: np.ndarray, rnd: random.Random, colours: tuple, cuts: list[int]) -> None:
    """The bot's own scenes, a new one at every cut, joined by a short cross-fade."""
    n, fh, fw = mm.shape[:3]
    edges = [0] + [c for c in cuts if 0 < c < n] + [n]
    last_kind, before = None, None
    for a, b in zip(edges, edges[1:]):
        last_kind = rnd.choice([k for k in scenery.KINDS if k != last_kind])
        painter = scenery.Painter(last_kind, fh, fw, colours, rnd.randrange(1 << 30))
        for i in range(a, b):
            frame = painter.paint((i - a) / FOOT_FPS)
            if before is not None and i - a < FADE_FRAMES:
                q = (i - a + 1) / (FADE_FRAMES + 1)
                frame = before * (1 - q) + frame * q
            mm[i] = (_soft_bottom(frame) * 255).astype(np.uint8)
        before = frame


def _soft_bottom(frame: np.ndarray) -> np.ndarray:
    """Sharp at the top, out of focus in the lower half."""
    h = frame.shape[0]
    small = gaussian_filter(frame[::4, ::4], (2.2, 2.2, 0))
    blur = np.repeat(np.repeat(small, 4, 0), 4, 1)[:h, : frame.shape[1]]
    m = np.clip((np.arange(h) / h - 0.5) / 0.25, 0, 1).astype(np.float32)[:, None, None]
    return frame * (1 - m) + blur * m
