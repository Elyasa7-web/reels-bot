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


def _hook_frame(removed: int, **fx):
    from types import SimpleNamespace
    from PIL import Image
    render._G.clear()
    render._G.update(fx=fx, fonts={}, scene=SimpleNamespace(rings=100), theme={"neon": (255, 0, 0)})
    img = Image.new("RGB", (540, 960))
    render._draw_hook(img, SimpleNamespace(outro=-1.0, removed=removed))
    return np.asarray(img)


def test_the_question_is_there_from_the_start_and_the_answer_only_at_the_end():
    texts = {"hook": "DO YOU KNOW THIS SONG?", "answer": "Artist - Song"}
    question, still, answer = (_hook_frame(n, **texts) for n in (0, 90, 96))
    assert question[:300].max() == 255 and np.array_equal(question, still)      # white question, no spoiler
    assert not np.array_equal(question, answer) and not question[400:].any()
    assert _hook_frame(0, requested=True)[600:].any() and not render.SHOW_PROGRESS


def test_a_name_the_font_cannot_draw_gives_no_answer_line():
    assert make_reel._song_label("Radiohead - Creep [avhK06MdPn4]", 1.0) == "Radiohead - Creep"
    assert make_reel._song_label("【Ado】うっせぇわ", 1.0) == ""

