"""Post the videos made in this run to Instagram Reels and YouTube Shorts.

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


def post_instagram(video_url: str, caption: str) -> None:
    res = _bot("POST", "social/ig-create", {"video_url": video_url, "caption": caption})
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
            return
        if code in ("ERROR", "EXPIRED"):
            print("instagram: processing failed", st)
            return
    print("instagram: timed out waiting for processing")


def post_youtube(path: Path, title: str, description: str, tags: list[str] | None = None,
                 category: str = "24") -> None:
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
    print("youtube:", "uploaded" if code in (200, 201) else f"failed {code}", raw[:200] if code not in (200, 201) else json.loads(raw).get("id"))


def main() -> None:
    for mp4 in sorted(OUT.glob("*.mp4")):
        base = mp4.stem
        caption = (OUT / f"{base}.txt").read_text("utf-8") if (OUT / f"{base}.txt").exists() else ""
        hook = caption.strip().splitlines()[0] if caption.strip() else "Can it escape all the rings?"
        meta = social_meta.read(OUT / f"{base}.social.json") or {}
        ig = meta.get("instagram", {})
        yt = meta.get("youtube", {})
        print(f"== {base}")
        try:
            aid = _asset_id(base)
            if aid:
                post_instagram(f"{os.environ['WORKER_URL'].rstrip('/')}/pub/v/{aid}.mp4", ig.get("caption", caption))
            else:
                print("instagram: release asset not found -> skipped")
        except Exception as exc:  # noqa: BLE001 — never fail the workflow
            print("instagram error:", exc)
        try:
            post_youtube(mp4, yt.get("title", f"{hook} #shorts"), yt.get("description", caption),
                         yt.get("tags"), yt.get("categoryId", "24"))
        except Exception as exc:  # noqa: BLE001
            print("youtube error:", exc)


if __name__ == "__main__":
    main()
