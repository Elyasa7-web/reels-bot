"""Reactive soundtrack: the music is muffled (low-passed) and quieter while the
ball is trapped inside the ring, and opens up loud and bright whenever it breaks
rings. Driven by the simulation's per-frame break counts."""
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt, sosfiltfilt

MIX_SR = 44100


def load_segment(src: Path, start: float, seconds: float, speed: float, speed_filter) -> np.ndarray:
    """Decode [start, start+seconds) of the (sped-up) track as stereo float32, shape (n, 2)."""
    filt = f"{speed_filter(MIX_SR, speed)},atrim=start={start}:duration={seconds},asetpts=PTS-STARTPTS"
    cmd = ["ffmpeg", "-v", "error", "-i", str(src), "-af", filt,
           "-ac", "2", "-ar", str(MIX_SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def apply_reactive_mix(music: np.ndarray, curve: np.ndarray, fps: int, cfg: dict) -> np.ndarray:
    """Crossfade between a muffled and a bright version of the music along `curve`."""
    n = len(music)
    t_samples = np.arange(n) / MIX_SR * fps
    o = np.interp(t_samples, np.arange(len(curve)), curve).astype(np.float32)[:, None]
    o = o * o * (3 - 2 * o)  # smoothstep: snappier open, softer close

    lp = butter(4, cfg["muffle_cutoff_hz"], btype="low", fs=MIX_SR, output="sos")
    muffled = sosfiltfilt(lp, music, axis=0).astype(np.float32)
    # a touch of low-mid warmth so the muffled part sounds "behind a wall", not thin
    lowmid = sosfilt(butter(2, [120, 500], btype="band", fs=MIX_SR, output="sos"), music, axis=0)
    muffled = muffled + 0.25 * lowmid.astype(np.float32)

    hp = butter(2, 3500, btype="high", fs=MIX_SR, output="sos")
    air = sosfilt(hp, music, axis=0).astype(np.float32)
    bright = music + cfg["open_air_boost"] * air   # extra sparkle on breaks

    g_in = 10 ** (cfg["muffle_gain_db"] / 20)
    g_out = 10 ** (cfg["open_gain_db"] / 20)
    mix = muffled * g_in * (1 - o) + bright * g_out * o
    return mix


def finish(mix: np.ndarray, fade_in: float, fade_out: float, target_lufs_rms_db: float) -> np.ndarray:
    n = len(mix)
    env = np.ones(n, np.float32)
    fi, fo = int(fade_in * MIX_SR), int(fade_out * MIX_SR)
    if fi:
        env[:fi] = np.linspace(0, 1, fi)
    if fo:
        env[-fo:] *= np.linspace(1, 0, fo)
    mix = mix * env[:, None]
    # loudness: match the loud (open) parts to the target, then soft-limit peaks
    frame = MIX_SR // 10
    blocks = mix[: n // frame * frame].reshape(-1, frame, 2)
    rms = np.sqrt((blocks ** 2).mean(axis=(1, 2)) + 1e-12)
    loud = np.percentile(rms, 90)
    gain = 10 ** (target_lufs_rms_db / 20) / max(loud, 1e-6)
    peak = float(np.percentile(np.abs(mix), 99.95))
    gain = min(gain, 1.25 / max(peak, 1e-6))  # never drive the limiter into crunch
    mix = mix * gain
    return 0.95 * np.tanh(mix * 1.1)  # gentle soft clip, peaks stay below 0.95


def write_wav(mix: np.ndarray, path: Path) -> None:
    pcm = (np.clip(mix, -1, 1) * 32767).astype("<i2")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(MIX_SR), "-ac", "2",
           "-i", "-", str(path)]
    subprocess.run(cmd, input=pcm.tobytes(), check=True)
