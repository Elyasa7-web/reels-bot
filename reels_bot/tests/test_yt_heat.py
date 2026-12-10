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
