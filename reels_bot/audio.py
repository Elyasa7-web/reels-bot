"""Music selection and analysis: pick a random track, find its best segment,
optionally speed it up, and compute per-frame loudness / beat / spectrum data."""
import json
import random
import subprocess
from pathlib import Path

import numpy as np

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
SR = 22050
SPECTRUM_BANDS = 96


def list_tracks(music_dir: Path) -> list[Path]:
    return sorted(p for p in music_dir.rglob("*") if p.suffix.lower() in AUDIO_EXTS)


def pick_track(music_dir: Path, history_file: Path, avoid_last: int) -> Path:
    tracks = list_tracks(music_dir)
    if not tracks:
        raise SystemExit(
            "Müzik listesi boş! Panel → 🎵 Müzik → Şarkı yükle ile yeni şarkı ekle.")
    recent = []
    if history_file.exists():
        recent = [h["track"] for h in json.loads(history_file.read_text("utf-8"))][-avoid_last:]
    fresh = [t for t in tracks if t.name not in recent] or tracks
    return random.choice(fresh)


def speed_filter(rate: int, speed: float) -> str:
    """Nightcore-style speed-up (tempo and pitch rise together), input-rate independent."""
    if speed == 1.0:
        return f"aresample={rate}"
    return f"aresample={rate},asetrate={int(rate * speed)},aresample={rate}"


def decode(path: Path, speed: float = 1.0) -> np.ndarray:
    """Decode any audio file to mono float32 at SR. speed>1 = 'sped up' (pitch rises too)."""
    filt = speed_filter(SR, speed)
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-af", filt,
           "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def _chroma_blocks(samples: np.ndarray, hop: int) -> np.ndarray:
    """12-bin pitch-class profile per block (harmony fingerprint)."""
    n = len(samples) // hop
    win = np.hanning(hop).astype(np.float32)
    freqs = np.fft.rfftfreq(hop, 1 / SR)
    sel = (freqs > 80) & (freqs < 4000)
    pc = (np.round(12 * np.log2(freqs[sel] / 440.0)).astype(int)) % 12
    out = np.zeros((n, 12), np.float32)
    for i in range(n):
        mag = np.abs(np.fft.rfft(samples[i * hop:(i + 1) * hop] * win))[sel]
        out[i] = np.bincount(pc, weights=mag, minlength=12)
    out /= np.linalg.norm(out, axis=1, keepdims=True) + 1e-9
    return out


def _db(x: np.ndarray) -> np.ndarray:
    return 20 * np.log10(np.maximum(x, 1e-6))


def chorus_drop(samples: np.ndarray) -> float:
    """Time (s) where the chorus / drop KICKS IN: the most repeated + loud 8 s part
    of the song (harmony self-similarity), then the biggest loudness jump just before it."""
    hop = SR // 2
    blocks = samples[: len(samples) // hop * hop].reshape(-1, hop)
    n = len(blocks)
    if n < 24:
        return 0.0
    rms = np.sqrt((blocks ** 2).mean(axis=1))
    chroma = _chroma_blocks(samples, hop)
    sim = chroma @ chroma.T
    idx = np.arange(n)
    sim[np.abs(idx[:, None] - idx[None, :]) < 8] = 0          # ignore the next/previous 4 s
    k = min(8, max(1, n // 4))
    repeat = np.sort(sim, axis=1)[:, -k:].mean(axis=1)
    norm = lambda x: (x - x.min()) / max(float(np.ptp(x)), 1e-9)
    score = 0.55 * norm(rms) + 0.45 * norm(repeat)
    core = 16                                                  # 8 s chorus core
    sums = np.convolve(score, np.ones(core), "valid")
    skip = int(n * 0.05)                                       # skip intros
    c = skip + int(np.argmax(sums[skip:]))
    # the drop is the strongest rise in (1 s smoothed) loudness around the core start
    loud = _db(np.sqrt(np.convolve(rms ** 2, np.ones(2) / 2, "same")))
    rise = np.zeros(n)
    rise[2:] = loud[2:] - loud[:-2]
    lo, hi = max(1, c - 8), min(n, c + 5)
    return float((lo + int(np.argmax(rise[lo:hi]))) * hop / SR)


def best_segment(samples: np.ndarray, seconds: float) -> float:
    """Start (s) of the clip: a short build-up, then the viral part (chorus / drop)
    hits about a quarter in, so the listener hears the music explode."""
    total = len(samples) / SR
    if total <= seconds + 1:
        return 0.0
    drop = chorus_drop(samples)
    lead = float(np.clip(seconds * 0.22, 5.0, 10.0))
    return float(np.clip(drop - lead, 0.0, total - seconds))


def analyse(samples: np.ndarray, fps: int, n_frames: int) -> dict:
    """Per video frame: env (0..1 loudness), beat (0..1 flash), spectrum (bands)."""
    spf = SR / fps
    win = int(spf * 2)
    env = np.zeros(n_frames, np.float32)
    spec = np.zeros((n_frames, SPECTRUM_BANDS), np.float32)
    window = np.hanning(2048).astype(np.float32)
    # log-spaced FFT bins, forced strictly increasing so no band is empty
    edges = np.geomspace(2, 700, SPECTRUM_BANDS + 1).astype(int) + np.arange(SPECTRUM_BANDS + 1)
    for i in range(n_frames):
        c = int(i * spf)
        seg = samples[max(0, c - win // 2): c + win // 2]
        env[i] = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
        fseg = samples[c: c + 2048]
        if len(fseg) == 2048:
            mag = np.abs(np.fft.rfft(fseg * window))
            spec[i] = [mag[a:b].mean() for a, b in zip(edges[:-1], edges[1:])]
    env /= max(np.percentile(env, 98), 1e-6)
    env = np.clip(env, 0, 1.2)
    onset = np.clip(np.diff(env, prepend=env[0]), 0, None)
    beat = np.zeros_like(env)
    level = 0.0
    thr = np.percentile(onset, 92)
    for i, o in enumerate(onset):
        level = max(level * 0.82, 1.0 if o > thr else 0.0)
        beat[i] = level
    spec = np.log1p(spec)
    # per-band normalisation so treble bars move as much as bass bars
    spec /= np.maximum(np.percentile(spec, 97, axis=0), 1e-6)
    return {"env": np.nan_to_num(env), "beat": beat,
            "spectrum": np.clip(np.nan_to_num(spec), 0, 1)}


def cut_audio(src: Path, dst: Path, start: float, seconds: float, speed: float) -> None:
    """Write the final soundtrack (segment + speed + fades) as AAC."""
    fade_out = 2.5
    filt = [speed_filter(44100, speed),f"atrim=start={start}:duration={seconds}", "asetpts=PTS-STARTPTS",
             "afade=t=in:d=0.3", f"afade=t=out:st={max(0, seconds - fade_out)}:d={fade_out}",
             "loudnorm=I=-14:TP=-1.5"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", ",".join(filt),
           "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(dst)]
    subprocess.run(cmd, check=True)
