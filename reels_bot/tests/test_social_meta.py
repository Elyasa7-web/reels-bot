import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import social_meta  # noqa: E402


def _meta(stem="Artist - Song", hook="wait until the end 👀", genre=None):
    return social_meta.build(hook, stem, 1.25, 42, genre or ["#pop", "#edm"], random.Random(1))


def test_instagram_caption_has_song_rings_and_at_most_5_hashtags():
    cap = _meta()["instagram"]["caption"]
    assert "Artist - Song (Sped Up)" in cap and "42 rings" in cap
    assert len([w for w in cap.split() if w.startswith("#")]) <= 5


def test_youtube_title_ends_with_shorts_and_fits_limit_even_for_long_names():
    title = _meta(stem="X" * 300)["youtube"]["title"]
    assert len(title) <= 100 and title.endswith("#shorts")
    assert _meta()["youtube"]["title"].startswith("Wait until the end")


def test_youtube_tags_stay_under_api_limit():
    tags = _meta()["youtube"]["tags"]
    assert sum(len(t) + 1 for t in tags) <= 500 and "ball simulation" in tags


def test_tiktok_caption_starts_hashtags_with_fyp():
    cap = _meta()["tiktok"]["caption"]
    assert "#fyp" in cap and len(cap) <= 2200


def test_write_and_read_roundtrip(tmp_path):
    p = tmp_path / "v.social.json"
    social_meta.write(p, _meta())
    assert social_meta.read(p)["youtube"]["categoryId"] == "24"
    assert social_meta.read(tmp_path / "missing.json") is None
