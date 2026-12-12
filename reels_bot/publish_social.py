"""Post the videos made in this run to Instagram Reels, YouTube Shorts and TikTok.

Runs in GitHub Actions after the videos are published as releases, only for the
scheduled daily runs. The Worker holds the account tokens (connected once in the
panel); a platform that isn't connected is skipped. Never fails the workflow.
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import cloud_sync
import social_meta
import stats

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
REPO = os.environ.get("GITHUB_REPOSITORY", "Elyasa7-web/reels-bot")


def _http(method: str, url: str, data: bytes | None = None, headers: dict | None = None,
          timeout: int = 120) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def _bot(method: str, action: str, payload: dict | None = None, params: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    raw = cloud_sync._api(method, f"/api/bot/{action}", params, body)
    return json.loads(raw or b"{}")


def _asset_id(base: str) -> int | None:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "reels-bot"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    code, _, raw = _http("GET", f"https://api.github.com/repos/{REPO}/releases/tags/v-{base}", headers=headers)
    if code != 200:
        return None
    for a in json.loads(raw).get("assets", []):
        if a["name"].endswith(".mp4"):
            return a["id"]
    return None


def post_instagram(video_url: str, caption: str, cover_ms: int | None = None) -> str | None:
    body = {"video_url": video_url, "caption": caption}
    if cover_ms is not None:
        body["thumb_offset"] = int(cover_ms)          # Reel cover = this frame
    res = _bot("POST", "social/ig-create", body)
    if res.get("skipped"):
        print("instagram: not connected / turned off -> skipped")
        return
    if not res.get("id"):
        print("instagram: create failed:", res)
        return
    cid = res["id"]
    for _ in range(40):                                  # Instagram processes the video (≤ ~7 min)
        time.sleep(10)
        st = _bot("GET", "social/ig-status", params={"id": cid})
        code = st.get("status_code")
        if code == "FINISHED":
            pub = _bot("POST", "social/ig-publish", {"id": cid})
            print("instagram: published", pub)
            return pub.get("media_id")
        if code in ("ERROR", "EXPIRED"):
            print("instagram: processing failed", st)
            return
    print("instagram: timed out waiting for processing")


def post_youtube(path: Path, title: str, description: str, tags: list[str] | None = None,
                 category: str = "24") -> str | None:
    res = _bot("GET", "social/yt-token")
    if res.get("skipped"):
        print("youtube: not connected / turned off -> skipped")
        return
    token = res.get("access_token")
    if not token:
        print("youtube: no token", res)
        return
    meta = {
        "snippet": {"title": title[:95], "description": description[:4900],
                    "tags": tags or ["shorts", "satisfying", "ballsimulation"], "categoryId": category},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    size = path.stat().st_size
    code, headers, raw = _http(
        "POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        json.dumps(meta).encode(), {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                    "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    location = headers.get("Location") or headers.get("location")
    if code != 200 or not location:
        print("youtube: start failed", code, raw[:300])
        return
    code, _, raw = _http("PUT", location, path.read_bytes(),
                         {"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"}, timeout=900)
    if code not in (200, 201):
        print("youtube: failed", code, raw[:200])
        return None
    vid = json.loads(raw).get("id")
    print("youtube: uploaded", vid)
    return vid


def comment_instagram(media_id: str | None, message: str) -> None:
    """First comment under the Reel (the song question) — pin it in the app."""
    if not media_id or not message:
        return
    res = _bot("POST", "social/ig-comment", {"media_id": str(media_id), "message": message})
    print("instagram: first comment", "ok" if res.get("id") else res)


def comment_youtube(video_id: str | None, message: str) -> None:
    """First comment under the Short. Needs the youtube.force-ssl scope (reconnect once)."""
    if not video_id or not message:
        return
    token = _bot("GET", "social/yt-token").get("access_token")
    if not token:
        return
    body = {"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": message}}}}
    code, _, raw = _http("POST", "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet",
                         json.dumps(body).encode(),
                         {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    print("youtube: first comment", "ok" if code == 200 else f"{code} {raw[:160]!r}")


def answer_requests(video_name: str) -> None:
    """Reply to the viewers whose request (approved in the panel) is this video's song."""
    entry = next((h for h in reversed(stats.load_history()) if h.get("video") == video_name), None)
    posts = (entry or {}).get("posts") or {}
    if not posts:
        return
    res = _bot("POST", "requests-answer", {"track": entry["track"], "part": entry.get("episode"),
                                           "platforms": sorted(posts)})
    for r in res.get("results", []):
        print(f"request reply on {r['platform']}: {r['status']} {r.get('error') or ''}")


TT_API = "https://open.tiktokapis.com/v2"
MB = 1024 * 1024
TT_CHUNK = 10 * MB
# most public first; unaudited TikTok apps only get private options until TikTok approves the app
TT_PRIVACY_PREF = ["PUBLIC_TO_EVERYONE", "FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"]


def tiktok_chunks(size: int, chunk: int = TT_CHUNK) -> list[tuple[int, int]]:
    """(first_byte, last_byte) ranges per TikTok's rules: files < 5 MB go whole; otherwise
    floor(size/chunk) chunks and the last one takes the remainder (allowed up to 128 MB)."""
    if size < 5 * MB:
        return [(0, size - 1)]
    count = max(1, size // chunk)
    ranges = [(i * chunk, (i + 1) * chunk - 1) for i in range(count - 1)]
    return ranges + [((count - 1) * chunk, size - 1)]


def _tt(method: str, path: str, token: str, body: dict | None = None) -> dict:
    code, _, raw = _http(method, f"{TT_API}{path}", json.dumps(body or {}).encode(),
                         {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    data = json.loads(raw or b"{}")
    if code != 200 or data.get("error", {}).get("code", "ok") != "ok":
        raise RuntimeError(f"tiktok {path} {code}: {data.get('error')}")
    return data.get("data", {})


def post_tiktok(path: Path, caption: str, cover_ms: int | None = None) -> str | None:
    res = _bot("GET", "social/tt-token")
    if res.get("skipped"):
        print("tiktok: not connected / turned off -> skipped")
        return
    token = res.get("access_token")
    if not token:
        print("tiktok: no token", res)
        return
    info = _tt("POST", "/post/publish/creator_info/query/", token)
    options = info.get("privacy_level_options") or ["SELF_ONLY"]
    privacy = next((p for p in TT_PRIVACY_PREF if p in options), options[0])
    size = path.stat().st_size
    ranges = tiktok_chunks(size)
    init = _tt("POST", "/post/publish/video/init/", token, {
        "post_info": {"title": caption[:2200], "privacy_level": privacy,
                      "disable_comment": False, "disable_duet": False, "disable_stitch": False,
                      "video_cover_timestamp_ms": int(cover_ms) if cover_ms is not None else 1000},
        "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                        "chunk_size": ranges[0][1] - ranges[0][0] + 1, "total_chunk_count": len(ranges)},
    })
    with path.open("rb") as f:
        for first, last in ranges:
            f.seek(first)
            code, _, raw = _http("PUT", init["upload_url"], f.read(last - first + 1), {
                "Content-Type": "video/mp4", "Content-Range": f"bytes {first}-{last}/{size}"}, timeout=600)
            if code not in (201, 206):
                print("tiktok: upload failed", code, raw[:200])
                return
    for _ in range(30):                                  # TikTok processes + moderates the video
        time.sleep(10)
        st = _tt("POST", "/post/publish/status/fetch/", token, {"publish_id": init["publish_id"]})
        if st.get("status") == "PUBLISH_COMPLETE":
            print(f"tiktok: published ({privacy})")
            return init["publish_id"]
        if st.get("status") == "FAILED":
            print("tiktok: failed", st.get("fail_reason"))
            return
    print(f"tiktok: uploaded ({privacy}), still processing")


def main() -> None:
    for mp4 in sorted(OUT.glob("*.mp4")):
        base = mp4.stem
        caption = (OUT / f"{base}.txt").read_text("utf-8") if (OUT / f"{base}.txt").exists() else ""
        hook = caption.strip().splitlines()[0] if caption.strip() else "Can it escape all the rings?"
        meta = social_meta.read(OUT / f"{base}.social.json") or {}
        ig = meta.get("instagram", {})
        yt = meta.get("youtube", {})
        tt = meta.get("tiktok", {})
        print(f"== {base}")
        try:
            aid = _asset_id(base)
            if aid:
                media_id = post_instagram(f"{os.environ['WORKER_URL'].rstrip('/')}/pub/v/{aid}.mp4",
                                          ig.get("caption", caption), meta.get("cover_ms"))
                stats.record_post(mp4.name, "instagram", media_id)
                comment_instagram(media_id, meta.get("first_comment", ""))
            else:
                print("instagram: release asset not found -> skipped")
        except Exception as exc:  # noqa: BLE001 — never fail the workflow
            print("instagram error:", exc)
        try:
            vid = post_youtube(mp4, yt.get("title", f"{hook} #shorts"), yt.get("description", caption),
                               yt.get("tags"), yt.get("categoryId", "24"))
            stats.record_post(mp4.name, "youtube", vid)
            comment_youtube(vid, meta.get("first_comment", ""))
        except Exception as exc:  # noqa: BLE001
            print("youtube error:", exc)
        try:
            stats.record_post(mp4.name, "tiktok", post_tiktok(mp4, tt.get("caption", caption), meta.get("cover_ms")))
        except Exception as exc:  # noqa: BLE001
            print("tiktok error:", exc)
        try:
            answer_requests(mp4.name)
        except Exception as exc:  # noqa: BLE001
            print("request reply error:", exc)


if __name__ == "__main__":
    main()
