"""YouTube 'most replayed' peak → clip start."""
import yt_heat


def _heat(values, seg=2.0):
    return [{"start_time": i * seg, "end_time": (i + 1) * seg, "value": v} for i, v in enumerate(values)]


def test_start_is_a_few_seconds_before_the_replay_peak():
    values = [0.2] * 100
    values[40:44] = [1.0] * 4                       # peak at 80-88 s
    start = yt_heat.peak_start(_heat(values), 200, 50)
    assert 74 <= start <= 80


def test_intro_replays_are_ignored():
    values = [0.3] * 100
    values[0:3] = [1.0] * 3                          # everybody "replays" the first seconds
    values[60] = 0.9
    assert yt_heat.peak_start(_heat(values), 200, 50) > 100


def test_start_leaves_room_for_the_whole_clip():
    values = [0.2] * 100
    values[97:] = [1.0] * 3                          # peak in the last seconds
    assert yt_heat.peak_start(_heat(values), 200, 50) <= 150


def test_no_heatmap_means_fallback():
    assert yt_heat.peak_start([], 200, 50) is None


def test_failed_search_returns_none(monkeypatch):
    monkeypatch.setattr(yt_heat, "_yt_dlp", lambda args: None)
    assert yt_heat.replay_start("any song", 200, 50) is None


def test_open_curve_is_clear_only_in_the_most_replayed_part():
    values = [0.3] * 100
    values[50:60] = [1.0] * 10                       # most replayed: 100-120 s
    curve = yt_heat.open_curve(_heat(values), song_start=90, seconds=40, speed=1.0)
    t = lambda s: curve[int(s / yt_heat.BLOCK_S)]
    assert t(2) == 0 and t(20) == 1 and t(38) == 0   # 92 s muffled, 110 s clear, 128 s muffled


def test_open_curve_follows_sped_up_song_time():
    values = [0.3] * 100
    values[50:60] = [1.0] * 10
    curve = yt_heat.open_curve(_heat(values), song_start=90, seconds=30, speed=1.18)
    assert curve[int(15 / yt_heat.BLOCK_S)] == 1     # 90 + 15*1.18 ≈ 108 s


def test_open_curve_without_heatmap_is_none():
    assert yt_heat.open_curve([], 0, 30, 1.0) is None
