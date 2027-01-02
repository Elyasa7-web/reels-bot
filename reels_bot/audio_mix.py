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
    """Crossfade between a muffled, quieter version (ball trapped in the ring) and
    the full, bright music (rings breaking) along `curve`."""
    n = len(music)
    t_samples = np.arange(n) / MIX_SR * fps
    o = np.interp(t_samples, np.arange(len(curve)), curve).astype(np.float32)[:, None]
    return _crossfade(music, o, cfg)


def _crossfade(music: np.ndarray, o: np.ndarray, cfg: dict) -> np.ndarray:
    """o (n, 1) 0..1: 0 = muffled and quieter, 1 = full bright music."""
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


HYPE_HOP = MIX_SR // 20                            # 50 ms loudness blocks


def _smooth_follow(x: np.ndarray, attack: float, release: float) -> np.ndarray:
    """One-pole follower: rises with time constant `attack`, falls with `release` (blocks)."""
    a_up, a_dn = 1 - np.exp(-1 / max(attack, 1e-3)), 1 - np.exp(-1 / max(release, 1e-3))
    out = np.empty_like(x)
    y = float(x[0])
    for i, v in enumerate(x):
        y += (v - y) * (a_up if v > y else a_dn)
        out[i] = y
    return out


def hype_curve(music: np.ndarray, range_db: float = 5.0) -> np.ndarray:
    """0..1 per 50 ms block: 1 in the song's loud, viral part (chorus / drop),
    0 in the quieter verse / build-up. Based on 1.5 s smoothed loudness."""
    mono = music.mean(axis=1)
    n = len(mono) // HYPE_HOP
    if n < 4:
        return np.ones(max(n, 1), np.float32)
    power = (mono[: n * HYPE_HOP].reshape(n, HYPE_HOP) ** 2).mean(axis=1)
    k = 30                                                # 1.5 s
    power = np.convolve(np.pad(power, (k // 2, k - k // 2 - 1), mode="edge"), np.ones(k) / k, "valid")
    db = 10 * np.log10(np.maximum(power, 1e-10))
    top = float(np.percentile(db, 90))
    return np.clip((db - (top - range_db)) / range_db, 0, 1).astype(np.float32)


def apply_chorus_mix(music: np.ndarray, hype: np.ndarray, cfg: dict) -> np.ndarray:
    """Muffled outside the chorus / drop, opens up loud and clear when it hits
    (0.25 s), closes again slowly (1.5 s) when the chorus is over."""
    ride = _smooth_follow(hype, attack=5, release=30)
    return _crossfade(music, to_samples(ride, len(music))[:, None], cfg)


def to_samples(curve: np.ndarray, n: int) -> np.ndarray:
    pos = (np.arange(n) + 0.5) / HYPE_HOP - 0.5
    return np.interp(pos, np.arange(len(curve)), curve).astype(np.float32)


def apply_hype_gain(mix: np.ndarray, hype: np.ndarray, quiet_db: float) -> np.ndarray:
    """Volume automation: full level in the viral part, `quiet_db` lower elsewhere.
    Swells up fast when the drop hits (0.25 s), settles back slowly (1.5 s)."""
    ride = _smooth_follow(hype, attack=5, release=30)
    gain_db = quiet_db * (1 - ride)
    return mix * to_samples(10 ** (gain_db / 20), len(mix))[:, None]


PENTATONIC = [0, 2, 4, 7, 9, 12, 14, 16]          # major pentatonic, two octaves


def _bell(freq: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * MIX_SR)) / MIX_SR
    env = np.exp(-t * 16) * (1 - np.exp(-t * 900))
    tone = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 2.01 * t) + 0.12 * np.sin(2 * np.pi * freq * 3.02 * t)
    return (tone * env).astype(np.float32)


def _thump(dur: float = 0.5) -> np.ndarray:
    t = np.arange(int(dur * MIX_SR)) / MIX_SR
    sweep = 2 * np.pi * (90 * t - 40 * t * t)                 # pitch drop 90 → ~50 Hz
    noise = np.random.default_rng(7).normal(0, 1, len(t)) * np.exp(-t * 30)
    return (np.sin(sweep) * np.exp(-t * 7) + 0.25 * noise).astype(np.float32)


def add_impact_sounds(mix: np.ndarray, states: list, fps: int, gain_db: float, root_hz: float) -> np.ndarray:
    """A soft musical 'ding' on every wall bounce (note from where the ball hits,
    panned left/right by its position) and a deep thump when the ball breaks out."""
    out = mix.copy()
    g = 10 ** (gain_db / 20)
    dt = 1.0 / fps
    thump = _thump()
    for i, st in enumerate(states):
        if st.outro >= 0:
            break
        at = int(i * dt * MIX_SR)
        for ang, age in st.impacts:
            if age <= dt * 1.01:                               # new bounce this frame
                step = PENTATONIC[int(((ang + np.pi) / (2 * np.pi)) * len(PENTATONIC)) % len(PENTATONIC)]
                bell = _bell(root_hz * 2 ** (step / 12), 0.45) * g
                pan = 0.5 + 0.4 * np.cos(ang)
                seg = out[at: at + len(bell)]
                seg[:, 0] += bell[: len(seg)] * (1 - pan) * 1.4
                seg[:, 1] += bell[: len(seg)] * pan * 1.4
        if st.shock_age <= dt * 1.01:                          # escape starts
            seg = out[at: at + len(thump)]
            seg += (thump[: len(seg)] * g * 1.6)[:, None]
    return out


LOOP_BLEND_S = 0.35
LOOP_MAX_DROP_DB = 6.0         # a quieter lead-in (a pause in the song) would sound like a hole


def loop_tail(music: np.ndarray, lead_in: np.ndarray) -> np.ndarray:
    """Replace the end of the clip with the music that comes right BEFORE its start, so the
    sound runs on without a gap when the Short loops."""
    k = len(lead_in)
    if not k or k >= len(music):
        return music
    rms = [float(np.sqrt((x ** 2).mean())) + 1e-9 for x in (lead_in, music[-k:])]
    if 20 * np.log10(rms[0] / rms[1]) < -LOOP_MAX_DROP_DB:
        return music                                          # the song simply plays on to the end
    ramp = np.clip(np.arange(k) / (LOOP_BLEND_S * MIX_SR), 0, 1).astype(np.float32)[:, None]
    tail = music[-k:] * np.sqrt(1 - ramp) + lead_in * np.sqrt(ramp)
    return np.concatenate([music[:-k], tail])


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
