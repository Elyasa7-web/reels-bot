import json

import publish_social


def test_uploads_tell_youtube_the_language(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    sent = []

    def http(method, url, data=None, headers=None, **_):
        sent.append(data)
        return (200, {"Location": "https://upload"}, b"") if method == "POST" else (200, {}, b'{"id": "abc"}')

    monkeypatch.setattr(publish_social, "_bot", lambda *a, **k: {"access_token": "t"})
    monkeypatch.setattr(publish_social, "_http", http)
    assert publish_social.post_youtube(video, "Title", "Text") == "abc"
    snippet = json.loads(sent[0])["snippet"]
    assert snippet["defaultLanguage"] == snippet["defaultAudioLanguage"] == "en" and snippet["categoryId"] == "24"
