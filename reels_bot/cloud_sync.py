"""Sync bot state with the Cloudflare Worker (which stores everything in R2).

    python cloud_sync.py pull   # music/, queue.txt, history.json  ← R2
    python cloud_sync.py push   # new videos + queue.txt, history.json → R2

Needs env: WORKER_URL (https://...workers.dev), BOT_TOKEN (shared secret).
Only the Python standard library is used.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PART_SIZE = 50 * 1024 * 1024          # multipart chunk (Worker request limit is 100 MB)
SINGLE_PUT_MAX = 90 * 1024 * 1024
STATE = {"state/queue.txt": ROOT / "queue.txt", "state/history.json": ROOT / "output" / "history.json"}


def _api(method: str, path: str, params: dict | None = None, body: bytes | None = None,
         content_type: str = "application/octet-stream") -> bytes:
    base = os.environ["WORKER_URL"].rstrip("/")
    url = f"{base}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {os.environ['BOT_TOKEN']}",
        "Content-Type": content_type,
        "User-Agent": "reels-bot-ci",
    })
    with urllib.request.urlopen(req, timeout=600) as resp:
        return resp.read()


def _list(prefix: str) -> list[dict]:
    return json.loads(_api("GET", "/api/bot/list", {"prefix": prefix}))["objects"]


def _get(key: str) -> bytes | None:
    try:
        return _api("GET", "/api/bot/get", {"key": key})
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _put(key: str, path: Path) -> None:
    size = path.stat().st_size
    if size <= SINGLE_PUT_MAX:
        _api("PUT", "/api/bot/put", {"key": key}, path.read_bytes())
        return
    up = json.loads(_api("POST", "/api/bot/mpu/create", {"key": key}))
    parts = []
    with path.open("rb") as fh:
        n = 1
        while chunk := fh.read(PART_SIZE):
            res = json.loads(_api("PUT", "/api/bot/mpu/part",
                                  {"key": key, "uploadId": up["uploadId"], "part": n}, chunk))
            parts.append(res)
            n += 1
    _api("POST", "/api/bot/mpu/complete", {"key": key, "uploadId": up["uploadId"]},
         json.dumps({"parts": parts}).encode(), "application/json")


def pull() -> None:
    music_dir = ROOT / "music"
    music_dir.mkdir(exist_ok=True)
    objs = _list("music/")
    for obj in objs:
        name = obj["key"].removeprefix("music/")
        if not name or "/" in name:
            continue
        data = _get(obj["key"])
        if data is not None:
            (music_dir / name).write_bytes(data)
    print(f"pulled {len(objs)} music files")
    for key, path in STATE.items():
        data = _get(key)
        if data is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f"pulled {key}")


def push() -> None:
    out = ROOT / "output"
    marker = ROOT / ".pushed"
    done = set(marker.read_text("utf-8").split()) if marker.exists() else set()
    for f in sorted(out.glob("*")):
        if f.suffix not in {".mp4", ".jpg", ".txt"} or f.name in done:
            continue
        _put(f"videos/{f.name}", f)
        done.add(f.name)
        print(f"uploaded videos/{f.name} ({f.stat().st_size / 1e6:.1f} MB)")
    marker.write_text("\n".join(sorted(done)), "utf-8")
    for key, path in STATE.items():
        if path.exists():
            _put(key, path)
            print(f"pushed {key}")


if __name__ == "__main__":
    {"pull": pull, "push": push}[sys.argv[1]]()
