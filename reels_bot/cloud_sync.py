"""Sync bot state with the Cloudflare Worker (Workers KV behind it).

    python cloud_sync.py pull   # music/, music/cues.json, queue.txt, history.json  ← KV
    python cloud_sync.py push   # queue.txt, history.json → KV

Videos are published to GitHub Releases by the workflow, not here.
Needs env WORKER_URL. Auth: inside GitHub Actions a fresh GitHub OIDC token is
requested for every call (no shared secret); locally BOT_TOKEN can be used.
Only the Python standard library is used.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = {
    "queue": ROOT / "queue.txt",
    "cues": ROOT / "music" / "cues.json",
    "history": ROOT / "output" / "history.json",
}
PUSH_BACK = ("queue", "history")   # cues are only edited in the panel


class WorkerError(RuntimeError):
    """HTTP error from the Worker. A normal exception (not SystemExit), so callers that
    must not fail — stats, posting to the next platform — can really catch it."""


def _auth_token() -> str:
    """GitHub Actions OIDC token (audience reels-bot), or BOT_TOKEN for local runs."""
    req_url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
    if req_url:
        req = urllib.request.Request(req_url + "&audience=reels-bot", headers={
            "Authorization": f"bearer {os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())["value"]
    return os.environ["BOT_TOKEN"]


def _api(method: str, path: str, params: dict | None = None, body: bytes | None = None) -> bytes | None:
    url = os.environ["WORKER_URL"].rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {_auth_token()}",
        "User-Agent": "reels-bot-ci",
    })
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise WorkerError(f"Worker {method} {path} -> HTTP {exc.code}: {exc.read()[:200]!r}") from exc


def pull() -> None:
    music_dir = ROOT / "music"
    music_dir.mkdir(exist_ok=True)
    # only the NAMES are pulled (empty placeholder files); the one song the bot
    # picks is downloaded later with fetch_music() — much faster than all of them
    listing = json.loads(_api("GET", "/api/bot/music"))["music"]
    for item in listing:
        name = item["name"]
        if "/" in name or "\\" in name or name.startswith("."):
            continue
        (music_dir / name).touch()
    print(f"listed {len(listing)} songs")
    broll_dir = ROOT / "broll"
    broll_dir.mkdir(exist_ok=True)
    clips = json.loads(_api("GET", "/api/bot/broll") or b'{"broll": []}')["broll"]
    for item in clips:
        name = item["name"]
        if "/" in name or "\\" in name or name.startswith("."):
            continue
        data = _api("GET", "/api/bot/broll-file", {"name": name})
        if data:
            (broll_dir / name).write_bytes(data)
    print(f"pulled {len(clips)} b-roll clips")
    for name, path in STATE.items():
        data = _api("GET", "/api/bot/state", {"name": name})
        if data is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f"pulled {name}")


def fetch_music(path: Path) -> None:
    """Download the real audio for a placeholder file picked by the bot."""
    data = _api("GET", "/api/bot/music-file", {"name": path.name})
    if not data:
        raise SystemExit(f"Şarkı indirilemedi: {path.name}")
    path.write_bytes(data)


def remove_music(name: str) -> None:
    """Take a used song off the list so it is never picked again."""
    _api("DELETE", "/api/bot/music-file", {"name": name})
    print(f"removed used song: {name}")


def push_preview(video: Path, meta: dict) -> None:
    """Preview clip first, then its settings: the panel shows it once the settings change."""
    _api("PUT", "/api/bot/preview-video", {"id": meta["id"]}, video.read_bytes())
    _api("PUT", "/api/bot/preview", None, json.dumps(meta, ensure_ascii=False).encode())
    print("preview sent to the panel")


def push() -> None:
    for name in PUSH_BACK:
        path = STATE[name]
        if path.exists():
            _api("PUT", "/api/bot/state", {"name": name}, path.read_bytes())
            print(f"pushed {name}")


if __name__ == "__main__":
    {"pull": pull, "push": push}[sys.argv[1]]()
