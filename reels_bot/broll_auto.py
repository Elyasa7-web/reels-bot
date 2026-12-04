"""Automatic B-roll: pick search words that fit the song (genre words in the file
name + how energetic the music is), ask the Worker to search Pexels (free stock
video), and download a handful of short portrait clips for this video only.

The clips only show through the rings while the ball is breaking out (the music
drops) — see render._draw_rings / footage.py.
"""
import json
import logging
import os
import random
import urllib.request
from pathlib import Path

log = logging.getLogger("reels_bot")
MAX_CLIP_BYTES = 15 * 1024 * 1024

# genre word in the song's file name → search ideas (first match wins)
GENRE_QUERIES = {
    ("phonk", "drift", "gym"): ["night city drive", "street racing night", "neon car", "drift smoke"],
    ("trap", "banger", "hip hop", "hip-hop", "rap"): ["city night", "neon lights street", "urban skyline night", "graffiti"],
    ("synthwave", "80s", "retro"): ["neon tunnel", "retro city night", "highway lights night", "palm trees sunset"],
    ("lofi", "lo-fi", "chill", "cafe", "jazz"): ["rain window", "coffee shop", "sunset city", "night street rain"],
    ("edm", "house", "festival", "electro", "dance"): ["concert lights", "festival crowd", "laser show", "dj party"],
    ("future bass", "bass", "dubstep"): ["aurora sky", "galaxy stars", "clouds timelapse", "lightning storm"],
    ("pop", "summer", "barcelona", "upbeat", "positive"): ["summer beach", "sunset ocean", "friends dancing", "city lights"],
    ("electronic", "techno", "synth"): ["abstract light", "neon lights", "particles light", "tunnel lights"],
    ("rock", "guitar", "metal"): ["concert crowd", "fire", "storm waves", "motorcycle"],
    ("piano", "sad", "emotional", "love", "two of us"): ["rain drops", "flowers bloom", "ocean calm", "candle light"],
}
HIGH_ENERGY = ["ocean waves crashing", "fireworks", "lightning storm", "city timelapse night", "waterfall"]
LOW_ENERGY = ["clouds timelapse", "flowers bloom", "ocean calm", "forest fog", "stars night sky"]


def queries_for(track_name: str, energy: float, rnd: random.Random, k: int = 3) -> list[str]:
    name = track_name.lower()
    pool: list[str] = []
    for words, ideas in GENRE_QUERIES.items():
        if any(w in name for w in words):
            pool = ideas[:]
            break
    pool += HIGH_ENERGY if energy >= 0.5 else LOW_ENERGY
    rnd.shuffle(pool)
    return pool[:k]


def genre_tags(track_name: str) -> list[str]:
    name = track_name.lower()
    tags = []
    for words in GENRE_QUERIES:
        for w in words:
            if w in name and " " not in w:
                tags.append("#" + w.replace("-", ""))
    return tags[:3]


def fetch(track_name: str, energy: float, dest: Path, rnd: random.Random, n_clips: int = 8) -> list[Path]:
    """Download up to n_clips clips into dest. Silently returns [] when the Worker,
    the Pexels key or the network is not available (procedural footage is used)."""
    if not os.environ.get("WORKER_URL"):
        return []
    try:
        import cloud_sync  # uses the same OIDC / BOT_TOKEN auth as the music sync
    except ImportError:
        return []
    dest.mkdir(parents=True, exist_ok=True)
    queries = queries_for(track_name, energy, rnd)
    per_q = max(2, n_clips // len(queries) + 1)
    found: list[dict] = []
    for q in queries:
        try:
            raw = cloud_sync._api("GET", "/api/bot/pexels", {"q": q, "n": per_q})
            data = json.loads(raw or b"{}")
        except Exception as exc:  # noqa: BLE001 — B-roll is optional, never fail the video
            log.warning("pexels search failed for %r: %s", q, exc)
            continue
        if data.get("disabled"):
            log.info("pexels: no API key set in the panel -> procedural footage")
            return []
        found += [dict(c, q=q) for c in data.get("clips", [])]
    rnd.shuffle(found)
    paths: list[Path] = []
    seen = set()
    for clip in found:
        if len(paths) >= n_clips or clip["id"] in seen:
            continue
        seen.add(clip["id"])
        out = dest / f"pexels_{clip['id']}.mp4"
        try:
            req = urllib.request.Request(clip["url"], headers={"User-Agent": "reels-bot"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read(MAX_CLIP_BYTES + 1)
            if len(data) > MAX_CLIP_BYTES or len(data) < 50_000:
                continue
            out.write_bytes(data)
            paths.append(out)
        except Exception as exc:  # noqa: BLE001
            log.warning("pexels download failed (%s): %s", clip["id"], exc)
    log.info("pexels: %d clips for %s (%s)", len(paths), track_name, ", ".join(queries))
    return paths
