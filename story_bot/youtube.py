"""Uploads an episode to the KARAR HATTI YouTube channel as a Short (Data API v3).

The panel keeps the login; it only hands out a short-lived token here.
"""
import json
import urllib.error
import urllib.request

import api

UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
COMMENT = "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet"
FILM_AND_ANIMATION = "1"


def token() -> str | None:
    """None: no channel is connected."""
    return api.call_json("GET", "social/yt-token").get("access_token")


def send(method: str, url: str, body: bytes, key: str, ctype: str = "application/json", **headers: str) -> tuple[dict, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers={"Authorization": f"Bearer {key}", "Content-Type": ctype, **headers})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"YouTube {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e


def details(title: str, description: str, tags: list[str]) -> dict:
    return {"snippet": {"title": title[:100], "description": description[:4900], "tags": tags, "categoryId": FILM_AND_ANIMATION,
                        "defaultLanguage": "tr", "defaultAudioLanguage": "tr"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}


def upload(film: bytes, title: str, description: str, tags: list[str]) -> str | None:
    key = token()
    if not key:
        return None
    headers, _ = send("POST", UPLOAD, json.dumps(details(title, description, tags)).encode(), key,
                      **{"X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(film))})
    where = next(v for k, v in headers.items() if k.lower() == "location")
    try:
        _, answer = send("PUT", where, film, key, "video/mp4")
    except OSError as e:                                    # cut off: the video may have arrived
        raise RuntimeError(f"YouTube cevap vermedi. Tekrar basmadan önce kanala bak, video yayında olabilir. ({e})") from e
    return json.loads(answer)["id"]


def comment(video: str, text: str) -> None:
    body = {"snippet": {"videoId": video, "topLevelComment": {"snippet": {"textOriginal": text}}}}
    send("POST", COMMENT, json.dumps(body).encode(), token() or "")
