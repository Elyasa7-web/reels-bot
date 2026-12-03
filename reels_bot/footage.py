"""Footage layer: a grayscale moving picture that shows *through* the rings while the
ball is escaping (like the reference reels). Uses the user's B-roll clips from
broll/ (cut into 3-5 s pieces, random order); with no clips it synthesises a
smooth, flowing texture so the effect always works.

The frames are written once to a raw uint8 file (half resolution, 30 fps) that the
render workers memory-map, so nothing big is copied between processes.
"""
import logging
import random
import subprocess
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter, zoom

log = logging.getLogger("reels_bot")
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
FOOT_FPS = 30
SCALE = 2          # footage is stored at 1/2 resolution and upsampled at render time


def list_clips(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in VIDEO_EXTS)


def build(clips: list[Path], seconds: float, w: int, h: int, seed: int, out: Path) -> dict:
    fw, fh = w // SCALE, h // SCALE
    n = int(seconds * FOOT_FPS) + 2
    mm = np.lib.format.open_memmap(out, mode="w+", dtype=np.uint8, shape=(n, fh, fw))
    rnd = random.Random(seed)
    if clips:
        _from_clips(mm, clips, fw, fh, rnd)
    else:
        _procedural(mm, rnd)
    mm.flush()
    log.info("footage: %s, %d frames (%s)", out.name, n, f"{len(clips)} clips" if clips else "procedural")
    return {"path": str(out), "step": None}


def _probe_duration(path: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def _from_clips(mm: np.ndarray, clips: list[Path], fw: int, fh: int, rnd: random.Random) -> None:
    n = mm.shape[0]
    durations = {c: _probe_duration(c) for c in clips}
    usable = [c for c, d in durations.items() if d > 1.0] or clips
    order = usable[:]
    rnd.shuffle(order)
    i, k = 0, 0
    while i < n:
        if k > len(order) * 40:            # clips unreadable → fill the rest procedurally
            _procedural(mm[i:], rnd)
            return
        clip = order[k % len(order)]
        k += 1
        seg = int(rnd.uniform(3.0, 5.0) * FOOT_FPS)
        dur = durations.get(clip, 0.0)
        start = rnd.uniform(0, max(0.0, dur - seg / FOOT_FPS - 0.2))
        frames = _decode(clip, start, seg, fw, fh)
        if frames is None or not len(frames):
            continue
        take = min(len(frames), n - i)
        mm[i:i + take] = frames[:take]
        i += take


def _decode(clip: Path, start: float, count: int, fw: int, fh: int) -> np.ndarray | None:
    vf = (f"scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh},"
          f"fps={FOOT_FPS},format=gray,eq=contrast=1.15")
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.2f}", "-i", str(clip), "-frames:v", str(count),
           "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    if not raw:
        return None
    return np.frombuffer(raw, np.uint8)[: len(raw) // (fw * fh) * fw * fh].reshape(-1, fh, fw)


def _procedural(mm: np.ndarray, rnd: random.Random) -> None:
    """Flowing smoke-like texture: smoothed 3-D noise, slowly drifting and morphing."""
    n, fh, fw = mm.shape
    rng = np.random.default_rng(rnd.randrange(1 << 30))
    gh, gw = 48, 27                                   # coarse grid, upsampled later
    period = 90
    vol = gaussian_filter(rng.random((period, gh, gw)).astype(np.float32), (6, 3.0, 3.0), mode="wrap")
    vol2 = gaussian_filter(rng.random((period, gh, gw)).astype(np.float32), (4, 1.0, 1.0), mode="wrap")
    for arr in (vol, vol2):
        arr -= arr.min()
        arr /= max(float(arr.max()), 1e-6)
    zy, zx = fh / gh, fw / gw
    for i in range(n):
        t = i * 0.35
        a, b = int(t) % period, (int(t) + 1) % period
        f = t - int(t)
        frame = (1 - f) * vol[a] + f * vol[b]
        detail = vol2[(i // 2) % period]
        frame = np.roll(frame, (int(i * 0.15) % gh, int(i * 0.07) % gw), axis=(0, 1))
        frame = 0.75 * frame + 0.25 * detail
        big = zoom(frame, (zy, zx), order=1)[:fh, :fw]
        big = np.clip((big - 0.38) / 0.3, 0, 1) ** 1.15
        mm[i] = (big * 255).astype(np.uint8)
