import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audio  # noqa: E402
import audio_mix  # noqa: E402

SR = audio_mix.MIX_SR


def _verse_then_chorus(verse_s: float = 8.0, chorus_s: float = 8.0) -> np.ndarray:
    t = np.arange(int((verse_s + chorus_s) * SR)) / SR
    amp = np.where(t < verse_s, 0.05, 0.5)
    mono = (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.stack([mono, mono], axis=1)


def test_hype_is_low_in_verse_and_high_in_chorus():
    hype = audio_mix.hype_curve(_verse_then_chorus())
    per_s = 20
    assert hype[2 * per_s: 6 * per_s].max() < 0.1
    assert hype[10 * per_s: 15 * per_s].min() > 0.9


def test_hype_gain_lowers_verse_and_keeps_chorus():
    music = _verse_then_chorus()
    out = audio_mix.apply_hype_gain(music, audio_mix.hype_curve(music), -8.0)
    verse_ratio = np.abs(out[3 * SR: 6 * SR]).max() / np.abs(music[3 * SR: 6 * SR]).max()
    chorus_ratio = np.abs(out[12 * SR: 15 * SR]).max() / np.abs(music[12 * SR: 15 * SR]).max()
    assert verse_ratio < 0.45          # about -8 dB
    assert chorus_ratio > 0.95         # full level


def test_best_segment_opens_right_before_the_drop():
    sr = audio.SR
    t = np.arange(int(120 * sr)) / sr
    amp = np.where((t > 60) & (t < 90), 0.6, 0.08)
    samples = (amp * np.sin(2 * np.pi * 330 * t)).astype(np.float32)
    start = audio.best_segment(samples, 45.0)
    assert 57.0 <= start <= 60.5       # drop at 60 s: no long build-up
