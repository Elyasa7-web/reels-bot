"""The clip opens loud with an escape and its sound loops without a gap."""
import random

import numpy as np

import audio
import audio_mix
from sim import Scene, build_offsets, countdown_beats, fit_countdown, plan_windows, simulate

FPS = 60


def test_the_first_escape_is_immediate_and_loud():
    hits = []
    for seed in range(12):
        play_s = 24 + seed % 6
        grid = np.round(np.arange(0.2, play_s, 60 / (85 + 7 * seed)) * FPS).astype(int)
        env = np.abs(np.sin(np.arange(int(play_s * FPS)) / 50)).astype(np.float32)
        rnd = random.Random(seed)
        windows = plan_windows(env, FPS, play_s, rnd, (60, 110), grid)
        rings = sum(w.rings for w in windows)
        scene = Scene(rings=rings, inner_r=245, spacing=5.6, ball_r=14, ball_speed=1150, hw=0.22, seed=seed,
                      offsets=tuple(build_offsets(windows, rnd).tolist()), balls=1 + seed % 2)
        states = simulate(scene, windows, FPS, play_s, 1.4)
        hits.append(next(i for i, s in enumerate(states) if s.removed > 0) / FPS)
        assert min(s.open for s in states[:60]) > 0.95                     # never muffled at the start
        assert states[int(play_s * FPS) - 1].removed == rings
        assert min(s.open for s in states) < 0.1                           # the trapped break is still there
    assert max(hits) < 1.3 and np.median(hits) < 0.9


def test_loop_tail_ends_with_the_music_before_the_clip():
    sr = audio_mix.MIX_SR
    song = np.repeat(np.sin(np.arange(12 * sr) / 30)[:, None], 2, 1).astype(np.float32)
    clip, lead = song[2 * sr:10 * sr], song[int(0.6 * sr):2 * sr]
    out = audio_mix.loop_tail(clip, lead)
    assert len(out) == len(clip) and np.allclose(out[: -len(lead)], clip[: -len(lead)])
    assert np.allclose(out[-sr // 2:], lead[-sr // 2:])                    # runs straight on into clip[0]
    assert audio_mix.loop_tail(clip, lead[:0]) is clip


def test_the_opening_is_fast_even_when_the_first_beats_were_missed():
    grid = np.round(np.arange(1.4, 25, 60 / 86) * FPS).astype(int)         # as found in a real song
    windows = plan_windows(np.ones(25 * FPS), FPS, 25, random.Random(1), (60, 110), grid)
    assert windows[0].start <= 0.9 * FPS


def test_a_quiet_start_moves_to_the_loud_part_and_a_loud_one_stays():
    t = np.arange(60 * audio.SR) / audio.SR
    song = (np.where((t > 26) & (t < 50), 0.5, 0.1) * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    assert 24.5 <= audio.loud_opening(song, 20.0, 25.0) <= 26.5
    assert audio.loud_opening(song, 27.0, 25.0) == 27.0
    assert audio.loud_opening(song, 40.0, 25.0) == 40.0                    # no room left in the song


def test_a_pause_before_the_clip_is_not_used_for_the_loop():
    clip = np.ones((8 * audio_mix.MIX_SR, 2), np.float32) * 0.5
    assert audio_mix.loop_tail(clip, clip[: audio_mix.MIX_SR] * 0.1) is clip


def _gaps(windows):
    return [(a.end, b.start) for a, b in zip(windows, windows[1:])]


def test_two_short_breaks_and_never_in_the_chorus():
    grid = np.round(np.arange(0.5, 27, 0.5) * FPS).astype(int)
    chorus = np.zeros(27 * FPS, bool)
    chorus[:9 * FPS] = chorus[19 * FPS:] = True
    for seed in range(5):
        gaps = _gaps(plan_windows(np.ones(27 * FPS), FPS, 27, random.Random(seed), (24, 29), grid, chorus=chorus))
        assert len(gaps) == 2
        assert all(b - a <= 3.2 * FPS and chorus[a:b].mean() <= 0.15 for a, b in gaps)


def test_no_break_when_everything_is_chorus():
    grid = np.round(np.arange(0.5, 27, 0.5) * FPS).astype(int)
    all_sung = np.ones(27 * FPS, bool)
    assert not _gaps(plan_windows(np.ones(27 * FPS), FPS, 27, random.Random(1), (24, 29), grid, chorus=all_sung))


def test_chorus_mask_is_the_loud_part():
    t = np.arange(30 * audio.SR) / audio.SR
    song = (np.where(t > 15, 0.5, 0.15) * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    mask = audio.chorus_mask(song, FPS, 30 * FPS)
    assert not mask[:13 * FPS].any() and mask[17 * FPS:].all()


def test_the_last_five_rings_break_one_by_one_on_the_beat():
    grid = np.round(np.arange(0.5, 26.01, 0.5) * FPS).astype(int)
    rnd = random.Random(3)
    windows = plan_windows(np.ones(26 * FPS), FPS, 26, rnd, (24, 29), grid)
    beats = countdown_beats(grid, windows[-1])
    windows = fit_countdown(windows, beats)
    rings = sum(w.rings for w in windows)
    scene = Scene(rings=rings, inner_r=245, spacing=11, ball_r=14, ball_speed=1150, hw=0.22, seed=3,
                  offsets=tuple(build_offsets(windows, rnd).tolist()))
    states = simulate(scene, windows, FPS, 26, 1.4, beats)
    assert [rings - states[b].removed for b in beats] == [5, 4, 3, 2, 1]
    assert states[26 * FPS - 1].removed == rings
    steps = np.diff([s.s_disp for s in states[:26 * FPS]])
    assert steps.min() >= 0 and max(s for s in steps[:beats[0]]) < 0.62     # no ring is skipped over


def test_replay_data_decides_what_the_chorus_is():
    loud = np.random.default_rng(1).normal(0, 0.3, 26 * audio.SR).astype(np.float32)
    replay = np.r_[np.ones(260), np.zeros(260)]
    mask = audio.chorus_mask(loud, FPS, 26 * FPS, replay)
    assert mask[:12 * FPS].all() and not mask[14 * FPS:].any()
    loud[13 * audio.SR:] *= 0.3
    useless = audio.chorus_mask(loud, FPS, 26 * FPS, np.ones(520))           # marks everything: loudness decides
    assert useless[:11 * FPS].all() and not useless[15 * FPS:].any()
