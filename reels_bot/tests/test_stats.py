import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stats  # noqa: E402


def _hist(tmp_path, entries):
    p = tmp_path / "history.json"
    p.write_text(json.dumps(entries), "utf-8")
    return p


def test_record_post_attaches_id_to_the_right_video(tmp_path):
    p = _hist(tmp_path, [{"video": "a.mp4"}, {"video": "b.mp4"}])
    stats.record_post("b.mp4", "youtube", "XYZ", p)
    stats.record_post("b.mp4", "instagram", None, p)          # failed post: nothing stored
    items = json.loads(p.read_text("utf-8"))
    assert "posts" not in items[0] and items[1]["posts"] == {"youtube": "XYZ"}


def test_weighted_choice_prefers_the_winner(tmp_path):
    rows = [{"theme": "gold", "stats": {"yt_views": 5000}} for _ in range(3)]
    rows += [{"theme": "mono", "stats": {"yt_views": 100}} for _ in range(3)]
    p = _hist(tmp_path, rows)
    rnd = random.Random(3)
    picks = [stats.weighted_choice(["gold", "mono", "ice"], "theme", rnd, p) for _ in range(400)]
    assert picks.count("gold") > picks.count("mono") * 2
    assert picks.count("ice") > 20                                 # untried option still tested


def test_weighted_choice_is_random_without_data(tmp_path):
    p = _hist(tmp_path, [])
    assert stats.weighted_choice(["x"], "theme", random.Random(1), p) == "x"
