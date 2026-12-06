"""Every post asks for the next song, and the cover is the finale breakout frame."""
import random
from types import SimpleNamespace

import social_meta
from make_reel import COVER_AFTER_BREAKOUT_S, _cover_frame
from sim import Window


def _meta(seed: int) -> dict:
    return social_meta.build("so satisfying", "Song", 1.0, 300, ["#pop"], random.Random(seed), 3)


def test_every_platform_asks_for_the_next_song():
    for seed in range(20):
        m = _meta(seed)
        assert any(a in m["instagram"]["caption"] for a in social_meta.SONG_ASKS)
        assert any(a in m["youtube"]["description"] for a in social_meta.SONG_ASKS)
        assert any(a in m["tiktok"]["caption"] for a in social_meta.TT_SONG_ASKS)


def _state(open_: float, shock: float, outro: float = -1.0):
    return SimpleNamespace(open=open_, shock_age=shock, outro=outro)


def test_cover_is_just_after_the_finale_breakout():
    fps = 60
    states = [_state(0.0, 9.0)] * 100                                  # trapped
    states += [_state(1.0, i / fps) for i in range(120)]               # finale escape starts at 100
    states += [_state(1.0, 9.0, 0.5)] * 30                             # outro
    idx = _cover_frame(states, Window(start=100, end=220, rings=200), fps)
    assert idx == 100 + round(COVER_AFTER_BREAKOUT_S * fps)


def test_cover_falls_back_when_no_breakout_found():
    states = [_state(0.0, 9.0)] * 300
    assert _cover_frame(states, Window(start=90, end=210, rings=50), 60) == 130
