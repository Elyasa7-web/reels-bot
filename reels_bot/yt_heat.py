"""YouTube 'Most replayed' heatmap → the part of a song people replay the most.

YouTube's Data API does not expose the heatmap, but every watch page carries it and
yt-dlp reads it (`heatmap`: ~100 segments with a 0..1 replay value). We search the
song, keep only uploads whose length matches our audio file (so the timeline lines
up), take the most viewed one and start the clip a few seconds before its replay peak.
Any failure (no network, bot check, no heatmap) returns None and the caller falls
back to cues.json / the chorus detector."""
import json
import logging
import re
import subprocess

import numpy as np

log = logging.getLogger("reels_bot")

SEARCH_RESULTS = 6
MAX_LENGTH_DIFF_S = 4.0       # same recording: lengths within a few seconds
SKIP_INTRO_S = 8.0            # everybody "replays" the first seconds: ignore them
SMOOTH_S = 6.0                # peak of a ~6 s stretch, not one spiky segment
LEAD_S = SMOOTH_S / 2         # the clip opens right where the most replayed stretch begins
TIMEOUT_S = 45
NOISE = re.compile(r"\((?:official|lyrics?|audio|video|visualizer|hd|4k)[^)]*\)|\[[^\]]*\]", re.I)


def _yt_dlp(args: list[str]) -> dict | None:
    cmd = ["yt-dlp", "-J", "--no-warnings", "--skip-download", *args]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             timeout=TIMEOUT_S, check=True).stdout
        return json.loads(out)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as e:
        log.info("youtube heatmap: yt-dlp failed (%s)", type(e).__name__)
        return None


def find_video(title: str, duration: float) -> str | None:
    """Id of the most viewed upload of this song whose length matches our file."""
    query = NOISE.sub("", title).strip() or title
    found = _yt_dlp(["--flat-playlist", f"ytsearch{SEARCH_RESULTS}:{query}"])
    entries = [e for e in (found or {}).get("entries") or []
               if e.get("duration") and abs(float(e["duration"]) - duration) <= MAX_LENGTH_DIFF_S]
    if not entries:
        return None
    return max(entries, key=lambda e: e.get("view_count") or 0)["id"]


def peak_start(heatmap: list[dict], duration: float, clip_s: float) -> float | None:
    """Clip start (s): LEAD_S before the most replayed ~SMOOTH_S stretch."""
    if len(heatmap) < 10:
        return None
    starts = np.array([h["start_time"] for h in heatmap], float)
    ends = np.array([h["end_time"] for h in heatmap], float)
    value = np.array([h["value"] for h in heatmap], float)
    seg = float(np.median(ends - starts)) or 1.0
    k = max(1, int(round(SMOOTH_S / seg)))
    smooth = np.convolve(value, np.ones(k) / k, "same")
    smooth[starts < SKIP_INTRO_S] = -1
    peak = float(starts[int(np.argmax(smooth))])
    return float(np.clip(peak - LEAD_S, 0.0, max(0.0, duration - clip_s)))


OPEN_FROM, OPEN_FULL = 0.55, 0.75   # replay value where the music starts / is fully open
BLOCK_S = 0.05                      # same 50 ms blocks as audio_mix.hype_curve


def replay(title: str, duration: float, clip_s: float) -> tuple[float | None, list[dict]]:
    """(start of the most replayed part in the original song or None, raw heatmap)."""
    vid = find_video(title, duration)
    if not vid:
        log.info("youtube heatmap: no matching upload for %r", title)
        return None, []
    info = _yt_dlp([f"https://www.youtube.com/watch?v={vid}"])
    heat = (info or {}).get("heatmap") or []
    start = peak_start(heat, duration, clip_s)
    log.info("youtube heatmap: %s → %s", vid, "none" if start is None else f"start {start:.0f}s")
    return start, heat


def replay_start(title: str, duration: float, clip_s: float) -> float | None:
    return replay(title, duration, clip_s)[0]


def open_curve(heatmap: list[dict], song_start: float, seconds: float, speed: float) -> np.ndarray | None:
    """0..1 per 50 ms block of the clip: 1 inside the most replayed part, 0 elsewhere.
    song_start is in original song time; the clip plays `speed` times faster."""
    if len(heatmap) < 10:
        return None
    mids = np.array([(h["start_time"] + h["end_time"]) / 2 for h in heatmap], float)
    value = np.array([h["value"] for h in heatmap], float)
    t = song_start + np.arange(int(seconds / BLOCK_S)) * BLOCK_S * speed
    v = np.interp(t, mids, value)
    return np.clip((v - OPEN_FROM) / (OPEN_FULL - OPEN_FROM), 0, 1).astype(np.float32)
