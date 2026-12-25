import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import look  # noqa: E402
import make_reel  # noqa: E402
import render  # noqa: E402


def test_torn_edges_only_widen_the_gap_and_look_irregular():
    tear = look.ragged_edges(2000, np.random.default_rng(1))
    assert tear.min() >= 0                               # the ball's own gap always stays free
    assert 0.3 < tear.max() < 0.8 and tear.std() > 0.05   # flakes, but the hole stays narrow
    assert np.abs(np.diff(tear)).max() > 0.15            # sudden steps, not one smooth curve


def test_left_and_right_tears_differ_and_repeat_for_the_same_seed():
    a, b = (look.ragged_edges(500, np.random.default_rng(s)) for s in (1, 2))
    assert not np.allclose(a, b)
    assert np.allclose(a, look.ragged_edges(500, np.random.default_rng(1)))


def test_every_theme_has_the_three_look_colours():
    assert all({"fill", "trap", "neon"} <= set(t) for t in render.THEMES.values())


def test_ball_size_comes_from_the_config():
    random.seed(0)
    assert make_reel._game_mode({"ball_radius_px": 17}, "classic")[2] == 17


def test_screen_shows_only_the_counter():
    assert not render.SHOW_PROGRESS and not render.SHOW_HOOK
