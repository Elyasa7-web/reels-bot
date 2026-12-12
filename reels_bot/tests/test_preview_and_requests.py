"""Preview helpers and the reply to viewers whose requested song was posted."""
import make_reel
import publish_social
import selection
import stats


def test_clock_is_readable_by_the_queue():
    for seconds, text in [(65.0, "1:05"), (8.0, "0:08"), (65.4, "1:05.4"), (59.96, "1:00"), (0.0, "0:00")]:
        assert make_reel._clock(seconds) == text
        assert abs(selection.parse_time(text) - seconds) < 0.06


def test_reply_names_track_part_and_only_posted_platforms(monkeypatch):
    sent = []
    monkeypatch.setattr(stats, "load_history", lambda: [
        {"video": "a.mp4", "track": "Other.mp3", "episode": 1, "posts": {"youtube": "x"}},
        {"video": "b.mp4", "track": "Shucks.mp3", "episode": 20, "posts": {"youtube": "y"}}])
    monkeypatch.setattr(publish_social, "_bot", lambda *a, **k: sent.append(a) or {"results": []})
    publish_social.answer_requests("b.mp4")
    assert sent == [("POST", "requests-answer", {"track": "Shucks.mp3", "part": 20, "platforms": ["youtube"]})]


def test_no_reply_when_nothing_was_posted(monkeypatch):
    monkeypatch.setattr(stats, "load_history", lambda: [{"video": "b.mp4", "track": "S.mp3"}])
    monkeypatch.setattr(publish_social, "_bot", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not call")))
    publish_social.answer_requests("b.mp4")
    publish_social.answer_requests("missing.mp4")
