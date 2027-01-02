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


def pick_track(music_dir: Path, history_file: Path, avoid_last: int, skip: frozenset = frozenset()) -> Path:
    tracks = [t for t in list_tracks(music_dir) if t.name not in skip]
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


DROP_LEAD_S = 0.5              # the first escape is planned this far into the clip


def best_segment(samples: np.ndarray, seconds: float) -> float:
    """Start (s) of the clip: the viral part (chorus / drop) kicks in almost at once —
    about 45 % of the feed swipes away during the first seconds."""
    total = len(samples) / SR
    if total <= seconds + 1:
        return 0.0
    drop = chorus_drop(samples)
    return float(np.clip(drop - DROP_LEAD_S, 0.0, total - seconds))


CHORUS_SHARE_OK = (0.15, 0.85)  # replay data that marks everything (or nothing) says nothing
FLAT_SONG_DB = 2.0
CHORUS_BELOW_DB = 3.0          # 2 s loudness this close to the clip's loud part = chorus


def chorus_mask(samples: np.ndarray, fps: int, n: int, replay: np.ndarray | None = None) -> np.ndarray:
    """(n,) bool per frame: the chorus / drop, where the music must never be muffled: the part
    people replay the most when YouTube knows it, else the loud part of the clip."""
    if replay is not None and len(replay):
        played = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(replay)), replay) > 0.5
        if CHORUS_SHARE_OK[0] < played.mean() < CHORUS_SHARE_OK[1]:
            return played
    hop = SR // 10
    m = len(samples) // hop
    if m < 25:
        return np.zeros(n, bool)
    power = (samples[: m * hop].reshape(m, hop).astype(float) ** 2).mean(axis=1)
    db = 10 * np.log10(np.convolve(np.pad(power, (10, 10), mode="edge"), np.ones(21) / 21, "valid") + 1e-12)
    at = np.minimum(np.arange(n) * 10 // fps, m - 1)
    if np.percentile(db, 90) - np.percentile(db, 15) < FLAT_SONG_DB:
        return np.zeros(n, bool)                        # no chorus can be told apart: the planner picks the calmest spots
    # fairly even songs: the quieter 40 % still counts as "not the chorus"
    return (db >= max(np.percentile(db, 90) - CHORUS_BELOW_DB, np.percentile(db, 40)))[at]


OPENING_SEARCH_S = 12.0        # how far the start may move to open on a loud moment
OPENING_LISTEN_S = 2.5         # what a viewer hears before deciding to swipe
OPENING_BELOW_DB = 2.0         # this close to the loud part counts as full sound


def loud_opening(samples: np.ndarray, start: float, seconds: float) -> float:
    """Move `start` forward to the first moment that is as loud as the clip's loud part, so
    the video does not open with a quiet verse. Just before the jump, never in the middle."""
    hop = SR // 4
    last = min(start + OPENING_SEARCH_S, len(samples) / SR - seconds)
    part = samples[int(start * SR): int((start + OPENING_SEARCH_S + seconds) * SR)]
    n = len(part) // hop
    k = int(OPENING_LISTEN_S * SR / hop)
    if last <= start or n <= k:
        return start
    power = (part[: n * hop].reshape(n, hop).astype(float) ** 2).mean(axis=1)
    level = 10 * np.log10(np.convolve(power, np.ones(k) / k, "valid") + 1e-12)
    tries = level[: int((last - start) * SR / hop) + 1]
    good = np.flatnonzero(tries >= np.percentile(level, 85) - OPENING_BELOW_DB)
    best = int(good[0]) if len(good) else int(np.argmax(tries))
    return start + best * hop / SR


BEAT_HOP = 256                 # onset envelope resolution: 256 / 22050 ≈ 11.6 ms
BPM_RANGE = (70.0, 180.0)
BPM_PRIOR = 120.0              # pop music centre; halves/doubles are weighed against it
ONSET_LAG = 700                # samples: flux peaks ~0.7 FFT windows before the hit is centred
BEAT_TIGHTNESS = 100.0         # how strongly the tracker keeps an even beat spacing


def onset_envelope(samples: np.ndarray) -> np.ndarray:
    """Spectral flux (log magnitude rises), one value per BEAT_HOP samples."""
    n_fft = 1024
    n = max(0, (len(samples) - n_fft) // BEAT_HOP)
    if n < 4:
        return np.zeros(max(n, 0), np.float32)
    idx = np.arange(n_fft)[None, :] + BEAT_HOP * np.arange(n)[:, None]
    frames = samples[idx] * np.hanning(n_fft).astype(np.float32)
    mag = np.log1p(10 * np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.clip(np.diff(mag, axis=0, prepend=mag[:1]), 0, None).sum(axis=1)
    k = int(SR / BEAT_HOP)                                   # remove the slow (1 s) trend
    flux = flux - np.convolve(flux, np.ones(k) / k, "same")
    flux = np.clip(flux, 0, None)
    return (flux / max(float(flux.std()), 1e-9)).astype(np.float32)


def _tempo_period(env: np.ndarray, rate: float) -> float:
    """Beat period in envelope frames: autocorrelation peak weighted around 120 BPM."""
    ac = np.correlate(env, env, "full")[len(env) - 1:]
    lo, hi = int(rate * 60 / BPM_RANGE[1]), int(rate * 60 / BPM_RANGE[0]) + 1
    lags = np.arange(lo, min(hi, len(ac) - 1))
    if len(lags) == 0:
        return rate * 60 / BPM_PRIOR
    bpm = 60 * rate / lags
    weight = np.exp(-0.5 * (np.log2(bpm / BPM_PRIOR) / 0.9) ** 2)
    best = int(lags[np.argmax(ac[lags] * weight)])
    if 1 <= best < len(ac) - 1:                              # parabolic refinement
        a, b, c = ac[best - 1], ac[best], ac[best + 1]
        den = a - 2 * b + c
        return best + (0.5 * (a - c) / den if den else 0.0)
    return float(best)


def beat_times(samples: np.ndarray) -> np.ndarray:
    """Beat times (s) of a clip: tempo from autocorrelation, then the dynamic-programming
    beat tracker (Ellis 2007) picks the strongest evenly spaced onsets."""
    env = onset_envelope(samples)
    rate = SR / BEAT_HOP
    if len(env) < rate * 2 or env.max() <= 0:
        return np.zeros(0)
    period = _tempo_period(env, rate)
    n = len(env)
    score = env.astype(np.float64).copy()
    back = np.full(n, -1)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    for t in range(lo, n):
        prev = np.arange(max(0, t - hi), t - lo + 1)
        gap = np.log((t - prev) / period)
        cand = score[prev] - BEAT_TIGHTNESS * gap * gap
        j = int(np.argmax(cand))
        if cand[j] > 0:
            score[t] += cand[j]
            back[t] = prev[j]
    # end on the best-scoring beat in the last period, then walk back
    t = n - int(period) + int(np.argmax(score[n - int(period):]))
    beats = []
    while t >= 0:
        beats.append(t)
        t = back[t]
    # a click enters the FFT window before it reaches the window centre: shift back
    return (np.array(beats[::-1], np.float64) * BEAT_HOP + ONSET_LAG) / SR


def beat_pulse(beats: np.ndarray, fps: int, n_frames: int, decay: float = 0.82) -> np.ndarray:
    """0..1 per video frame: 1 on every beat, fading out until the next one."""
    hit = np.zeros(n_frames, np.float32)
    for b in beats:
        i = int(round(b * fps))
        if 0 <= i < n_frames:
            hit[i] = 1.0
    out, level = np.zeros(n_frames, np.float32), 0.0
    for i in range(n_frames):
        level = max(level * decay, hit[i])
        out[i] = level
    return out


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
    beats = beat_times(samples)
    if len(beats) >= 4:                       # visuals pulse on the real beat grid
        beat = beat_pulse(beats, fps, n_frames)
    spec = np.log1p(spec)
    # per-band normalisation so treble bars move as much as bass bars
    spec /= np.maximum(np.percentile(spec, 97, axis=0), 1e-6)
    return {"env": np.nan_to_num(env), "beat": beat, "beats": beats,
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
