"""Breakouts land on the beat: beat tracker, beat-snapped windows, time-warped physics."""
import random

import numpy as np

import audio
from make_reel import ROUND_RINGS, _round_rings, _scale_windows
from sim import Scene, build_offsets, plan_windows, simulate

FPS = 60
BPM = 128


def _click_track(seconds: float, bpm: float = BPM, first: float = 0.3) -> np.ndarray:
    rng = np.random.default_rng(0)
    x = np.zeros(int(audio.SR * seconds), np.float32)
    for b in np.arange(first, seconds - 0.1, 60 / bpm):
        i = int(b * audio.SR)
        x[i:i + 400] += rng.standard_normal(400).astype(np.float32) * np.exp(-np.arange(400) / 80)
    return x + 0.01 * rng.standard_normal(len(x)).astype(np.float32)


def test_beat_tracker_finds_tempo_and_phase_of_a_click_track():
    beats = audio.beat_times(_click_track(20))
    assert abs(np.median(np.diff(beats)) - 60 / BPM) < 0.01
    assert abs(beats[0] - 0.3) < 0.02                      # on the click, not a window early


def test_beat_pulse_peaks_on_every_beat():
    pulse = audio.beat_pulse(np.array([0.5, 1.0]), FPS, 90)
    assert pulse[30] == 1.0 and pulse[60] == 1.0 and pulse[45] < 0.1


def _plan(seconds: float = 50, seed: int = 1):
    grid = np.round(np.arange(0.3, seconds, 60 / BPM) * FPS).astype(int)
    env = np.abs(np.sin(np.arange(int(seconds * FPS)) / 40)).astype(np.float32)
    play_s = seconds - 3
    return grid, play_s, plan_windows(env, FPS, play_s, random.Random(seed), (60, 110), grid)


def test_every_breakout_starts_and_ends_on_a_beat():
    grid, play_s, windows = _plan()
    assert 2 <= len(windows) <= 4                    # a few LONG escapes, not many short ones
    assert all(w.end - w.start >= 5 * FPS for w in windows) and windows[0].start >= 2.5 * FPS
    for w in windows[:-1]:
        assert w.start in grid and w.end in grid
    assert windows[-1].start in grid and windows[-1].end == int(play_s * FPS)   # finale ends with the music


def test_ball_breaks_out_on_the_planned_beat():
    hit, total = 0, 0
    for seed in range(3):
        grid, play_s, windows = _plan(seed=seed)
        windows = _scale_windows(windows, 2000)
        rnd = random.Random(seed)
        scene = Scene(rings=2000, inner_r=225, spacing=10.0, ball_r=10, ball_speed=1150, hw=0.32,
                      seed=seed, offsets=tuple(build_offsets(windows, rnd).tolist()))
        states = simulate(scene, windows, FPS, play_s, 3.0)
        starts = [i for i in range(1, len(states)) if states[i].shock_age < states[i - 1].shock_age]
        for w in windows:
            total += 1
            hit += any(abs(s - w.start) <= 2 for s in starts)        # within 2 frames = 33 ms
        assert states[int(play_s * FPS) - 1].removed == 2000          # counter reaches 0 with the music
    assert hit / total >= 0.8


def test_start_number_is_round():
    assert _round_rings(1554) == 1500 and _round_rings(2300) == 2500 and _round_rings(400) == 1000
    assert all(r % 500 == 0 for r in ROUND_RINGS)


def test_rings_never_spin_or_jump():
    for seed in range(4):
        _, play_s, windows = _plan(seed=seed)
        scene = Scene(rings=sum(w.rings for w in windows), inner_r=245, spacing=5.6, ball_r=14, ball_speed=1150,
                      hw=0.22, seed=seed, offsets=tuple(build_offsets(windows, random.Random(seed)).tolist()))
        rot = np.unwrap([s.rot for s in simulate(scene, windows, FPS, play_s, 3.0)])
        assert np.degrees(np.abs(np.diff(rot)).max() * FPS) < 20          # degrees per second


def test_the_most_replayed_part_is_open():
    n = 40 * FPS
    replay = np.zeros(800)
    replay[400:640] = 1                                                   # 20-32 s of the clip
    windows = plan_windows(np.ones(n), FPS, 40, random.Random(2), (60, 110), np.arange(30, n, 30), replay)
    opened = np.zeros(n, bool)
    for w in windows:
        opened[w.start:w.end] = True
    assert opened[21 * FPS:31 * FPS].mean() > 0.95
