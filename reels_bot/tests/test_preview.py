"""Preview helpers."""
import make_reel
import selection


def test_clock_is_readable_by_the_queue():
    for seconds, text in [(65.0, "1:05"), (8.0, "0:08"), (65.4, "1:05.4"), (59.96, "1:00"), (0.0, "0:00")]:
        assert make_reel._clock(seconds) == text
        assert abs(selection.parse_time(text) - seconds) < 0.06
