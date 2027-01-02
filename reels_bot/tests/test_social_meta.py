import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import social_meta  # noqa: E402


def _meta(stem="Artist - Song", hook="wait until the end 👀", genre=None):
    return social_meta.build(hook, stem, 1.25, 42, genre or ["#pop", "#edm"], random.Random(1))


def test_instagram_caption_has_song_and_at_most_5_hashtags():
    cap = _meta()["instagram"]["caption"]
    assert "Artist - Song (Sped Up)" in cap
    assert len([w for w in cap.split() if w.startswith("#")]) <= 5


def test_youtube_title_has_no_hashtag_and_fits_limit_even_for_long_names():
    title = _meta(stem="X" * 300)["youtube"]["title"]
    assert len(title) <= 95 and "#" not in title
    title = _meta()["youtube"]["title"]
    assert "42" in title and "Rings" in title and "Artist" not in title   # a question, no spoiler
    assert "Artist - Song" in _meta()["youtube"]["description"]


def test_long_story_goes_to_youtube_only_short_captions_elsewhere():
    import stories
    story = stories.get("bees_hexagon")
    m = social_meta.build("wait for it", "Artist - Song", 1.0, 500, ["#pop"], random.Random(3), 7,
                          "hexagon", story)
    assert story["title"] in m["youtube"]["description"]
    assert story["title"] not in m["instagram"]["caption"] and story["title"] not in m["tiktok"]["caption"]
    assert "Hexagon" in m["youtube"]["title"]
    assert m["instagram"]["caption"].startswith("Part 7 · ")             # series number stays first


def test_story_pick_fits_the_video_and_skips_recent_ones():
    import stories
    rnd = random.Random(0)
    for _ in range(50):
        s = stories.pick(rnd, ["hexagon"], recent=["bees_hexagon"])
        assert s["id"] != "bees_hexagon"
    every = [s["id"] for s in stories.STORIES]
    assert stories.pick(rnd, ["any"], recent=every)["id"] in every     # all used → still picks


def test_youtube_gets_no_hidden_tags(tmp_path, monkeypatch):
    import publish_social
    assert "tags" not in _meta()["youtube"]
    sent = []

    def fake_http(method, url, body=None, headers=None, **_kw):
        sent.append(body)
        return (200, {"Location": "https://upload"}, b"") if method == "POST" else (200, {}, b'{"id": "abc"}')

    monkeypatch.setattr(publish_social, "_bot", lambda *a, **k: {"access_token": "test"})
    monkeypatch.setattr(publish_social, "_http", fake_http)
    mp4 = tmp_path / "v.mp4"
    mp4.write_bytes(b"x")
    assert publish_social.post_youtube(mp4, "Title", "Text") == "abc"
    assert "tags" not in json.loads(sent[0])["snippet"]


def test_tiktok_caption_starts_hashtags_with_fyp():
    cap = _meta()["tiktok"]["caption"]
    assert "#fyp" in cap and len(cap) <= 2200


def test_write_and_read_roundtrip(tmp_path):
    p = tmp_path / "v.social.json"
    social_meta.write(p, _meta())
    assert social_meta.read(p)["youtube"]["categoryId"] == "24"
    assert social_meta.read(tmp_path / "missing.json") is None


def test_every_story_is_told_once_before_any_repeats():
    import stories
    rnd, told = random.Random(2), []
    for _ in range(len(stories.STORIES)):
        told.append(stories.pick(rnd, ["hexagon", "music"], stories.used_this_round(told))["id"])
    assert len(set(told)) == len(stories.STORIES)           # a full round, no repeats
    assert stories.used_this_round(told) == []               # then it starts over


def test_song_names_lose_upload_leftovers_but_keep_the_version():
    from social_meta import clean_song
    for raw, want in {
        "east coast [avhK06MdPn4]": "east coast",
        "Roar - Christmas Kids (Lyrics) [9o0pXI5jkyg]": "Roar - Christmas Kids",
        "YNW Melly - Murder On My Mind [Official Video]": "YNW Melly - Murder On My Mind",
        "BTS (방탄소년단) Butter Official MV": "BTS (방탄소년단) Butter",
        "The Rare Occasions  Notion Official Music Video": "The Rare Occasions Notion",
        "Seafret - Atlantis (Official Sped Up Version)": "Seafret - Atlantis (Sped Up Version)",
        "Dion Timmer - Shiawase (VIP) [Monstercat Release]": "Dion Timmer - Shiawase (VIP)",
        "Powfu - death bed (coffee for your head) (Official Video) ft. beabadoobee": "Powfu - death bed (coffee for your head) ft. beabadoobee",
        "KYLE - iSpy feat. Lil Yachty [Official Music Video]": "KYLE - iSpy feat. Lil Yachty",
        "【Ado】うっせぇわ": "【Ado】うっせぇわ", "(Official Video)": "(Official Video)",
    }.items():
        assert clean_song(raw) == want


def test_the_title_asks_and_ends_with_the_part():
    title = social_meta.build("hook", "Artist - Song", 1.0, 1500, [], random.Random(1), 83)["youtube"]["title"]
    assert ("?" in title or title.startswith("Name")) and title.endswith("· Part 83")
