"""Learn what works: remember each post's id, collect its numbers later, and
nudge the next videos' random choices (theme, trail, opening hook) toward what
performed best — while still trying everything now and then.

    python stats.py      # refresh numbers for posts of the last 30 days (CI, before render)

Numbers are stored in history.json (synced to Cloudflare), per video:
    "posts": {"instagram": "<media id>", "youtube": "<video id>", "tiktok": "<publish id>"}
    "stats": {"ig_views": 1234, "ig_shares": 5, "yt_views": 900, "updated": "..."}
"""
from __future__ import annotations

import json
import random
import statistics
import time
from datetime import datetime, timedelta
from pathlib import Path

import cloud_sync

ROOT = Path(__file__).resolve().parent
HISTORY = ROOT / json.loads((ROOT / "config.json").read_text("utf-8"))["history_file"]
MAX_AGE_DAYS = 30
MIN_AGE_HOURS = 20            # too early to judge a post before this
EXPLORE = 0.25                # share of picks that ignore the numbers (keep testing new things)
MIN_SAMPLES = 2               # an option needs this many judged videos before it counts
YT_BATCH = 50                 # videos.list takes at most 50 ids per call
RECENT_AVOID = 2              # never reuse a value from the last 2 videos (when enough choices)


def _load(path: Path) -> list[dict]:
    return json.loads(path.read_text("utf-8")) if path.exists() else []


def _save(path: Path, items: list[dict]) -> None:
    path.write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")


def record_post(video_name: str, platform: str, post_id: str | None, path: Path = HISTORY) -> None:
    """Called by publish_social after a successful post."""
    if not post_id:
        return
    items = _load(path)
    for h in reversed(items):
        if h.get("video") == video_name:
            h.setdefault("posts", {})[platform] = str(post_id)
            _save(path, items)
            return


def score(entry: dict) -> float | None:
    """One number per video: views + shares/saves weigh extra (they drive reach)."""
    st = entry.get("stats") or {}
    views = (st.get("ig_views") or 0) + (st.get("yt_views") or 0)
    if not views:
        return None
    return views + 20 * ((st.get("ig_shares") or 0) + (st.get("ig_saved") or 0))


def without_recent(options: list, key: str, items: list[dict]) -> list:
    """Variety rule: drop the values of `key` used by the last videos, so the same
    shape / mode / theme never comes back to back. With 4+ distinct values the last
    2 are skipped, with 2-3 values only the last one; something is always left."""
    distinct = list(dict.fromkeys(options))
    skip_n = min(RECENT_AVOID, len(distinct) - 2) if len(distinct) >= 4 else min(1, len(distinct) - 1)
    recent = [h.get(key) for h in items if h.get(key) is not None][-skip_n:] if skip_n > 0 else []
    kept = [o for o in options if o not in recent]
    return kept or options


def weighted_choice(options: list, key: str, rnd: random.Random | None = None,
                    path: Path = HISTORY) -> object:
    """Pick from `options`, favouring values of `key` whose past videos scored higher.
    Unknown / rarely tried options keep a neutral weight so they still get tested.
    Values used by the most recent videos are left out first (see without_recent)."""
    rnd = rnd or random
    if not options:
        return None
    history = _load(path)
    options = without_recent(options, key, history)
    if rnd.random() < EXPLORE:
        return rnd.choice(options)
    scored = [(h.get(key), s) for h in history if (s := score(h)) is not None]
    if len(scored) < 4:
        return rnd.choice(options)
    med = statistics.median(s for _, s in scored) or 1.0
    weights = []
    for opt in options:
        mine = [s / med for v, s in scored if v == opt]
        weights.append(min(3.0, statistics.mean(mine)) if len(mine) >= MIN_SAMPLES else 1.0)
    return rnd.choices(options, weights=[max(0.2, w) for w in weights])[0]


# ---------------------------------------------------------------- collecting (CI)
def _ig_numbers(media_id: str) -> dict:
    from publish_social import _bot
    try:
        res = _bot("GET", "social/ig-insights", params={"id": media_id})
    except cloud_sync.WorkerError as exc:      # e.g. the insights permission is missing
        res = {"error": str(exc)}
    if res.get("error") or res.get("skipped"):
        print("instagram stats:", res)
        return {}
    return {f"ig_{k}": int(v or 0) for k, v in res.items() if k in ("views", "reach", "saved", "shares", "likes", "comments")}


def _yt_numbers(video_ids: list[str]) -> dict:
    from publish_social import _bot, _http
    res = _bot("GET", "social/yt-token")
    token = res.get("access_token")
    if not token or not video_ids:
        return {}
    out = {}
    for start in range(0, len(video_ids), YT_BATCH):
        code, _, raw = _http("GET", "https://www.googleapis.com/youtube/v3/videos?part=statistics&id="
                             + ",".join(video_ids[start:start + YT_BATCH]), headers={"Authorization": f"Bearer {token}"})
        if code != 200:
            print("youtube stats: HTTP", code, "(reconnect YouTube in the panel to allow reading views)")
            continue
        for v in json.loads(raw).get("items", []):
            s = v.get("statistics", {})
            out[v["id"]] = {"yt_views": int(s.get("viewCount", 0)), "yt_likes": int(s.get("likeCount", 0))}
    return out


def _judgeable(h: dict, now: datetime) -> bool:
    try:
        made = datetime.strptime(h["time"], "%Y-%m-%d_%H%M%S")
    except (KeyError, ValueError):
        return False
    return timedelta(hours=MIN_AGE_HOURS) <= now - made <= timedelta(days=MAX_AGE_DAYS)


def collect(path: Path = HISTORY) -> int:
    items = _load(path)
    now = datetime.now()
    todo = [h for h in items if h.get("posts") and _judgeable(h, now)]
    yt = _yt_numbers([h["posts"]["youtube"] for h in todo if h["posts"].get("youtube")])
    for h in todo:
        st = dict(h.get("stats") or {})
        if h["posts"].get("instagram"):
            st.update(_ig_numbers(h["posts"]["instagram"]))
        st.update(yt.get(h["posts"].get("youtube", ""), {}))
        st["updated"] = time.strftime("%Y-%m-%d %H:%M")
        h["stats"] = st
    _save(path, items)
    print(f"stats: refreshed {len(todo)} posts")
    return len(todo)


if __name__ == "__main__":
    try:
        collect()
    except Exception as exc:  # noqa: BLE001 — stats must never block the daily video
        print("stats error:", exc)
