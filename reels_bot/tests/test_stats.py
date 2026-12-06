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


def test_variety_skips_the_last_two_shapes():
    import stats
    shapes = ["circle", "circle", "hexagon", "square", "pentagon", "octagon"]
    hist = [{"shape": "square"}, {"shape": "circle"}]
    assert set(stats.without_recent(shapes, "shape", hist)) == {"hexagon", "pentagon", "octagon"}


def test_variety_with_three_options_only_skips_the_last_one():
    import stats
    variants = ["single", "single", "two-balls", "growing"]
    assert set(stats.without_recent(variants, "balls", [{"balls": "growing"}, {"balls": "single"}])) \
        == {"two-balls", "growing"}


def test_never_the_same_shape_twice_in_a_row(tmp_path):
    import json
    import random
    import stats
    path = tmp_path / "h.json"
    items, rnd = [], random.Random(5)
    for _ in range(40):
        path.write_text(json.dumps(items), "utf-8")
        s = stats.weighted_choice(["circle", "hexagon", "square", "pentagon", "octagon"], "shape", rnd, path)
        assert not items or s not in [h["shape"] for h in items[-2:]]
        items.append({"shape": s})


def test_episode_continues_from_the_real_number_of_videos(tmp_path):
    import json
    from make_reel import _next_episode
    h = tmp_path / "history.json"
    old = [{"video": f"v{i}.mp4"} for i in range(10)] + [{"video": "v10.mp4", "episode": 1}]
    h.write_text(json.dumps(old), "utf-8")
    assert _next_episode(h) == 12                 # 11 videos exist → the next one is Day 12
    h.write_text(json.dumps(old + [{"video": "v11.mp4", "episode": 12}]), "utf-8")
    assert _next_episode(h) == 13
    assert _next_episode(tmp_path / "missing.json") == 1
