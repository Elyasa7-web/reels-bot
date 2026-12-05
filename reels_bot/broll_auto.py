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
    ("phonk", "drift", "gym"): ["night city drive", "street racing night", "neon car", "drift smoke",
                                "sports car night", "tokyo night street", "motorcycle night", "gym workout",
                                "boxing training", "tunnel driving night"],
    ("trap", "banger", "hip hop", "hip-hop", "rap"): ["city night", "neon lights street", "urban skyline night",
                                                     "graffiti", "skateboard", "basketball street",
                                                     "money counting", "luxury car", "rooftop city"],
    ("synthwave", "80s", "retro"): ["neon tunnel", "retro city night", "highway lights night", "palm trees sunset",
                                    "arcade", "vhs", "miami night", "neon sign"],
    ("lofi", "lo-fi", "chill", "cafe", "jazz"): ["rain window", "coffee shop", "sunset city", "night street rain",
                                                 "cat sleeping", "reading book", "train window", "snow falling"],
    ("edm", "house", "festival", "electro", "dance"): ["concert lights", "festival crowd", "laser show",
                                                       "dj party", "club lights", "fireworks", "dancing crowd"],
    ("future bass", "bass", "dubstep"): ["aurora sky", "galaxy stars", "clouds timelapse", "lightning storm",
                                         "nebula space", "northern lights", "sky flight clouds"],
    ("pop", "summer", "barcelona", "upbeat", "positive"): ["summer beach", "sunset ocean", "friends dancing",
                                                          "city lights", "surfing", "road trip", "pool party"],
    ("electronic", "techno", "synth"): ["abstract light", "neon lights", "particles light", "tunnel lights",
                                        "liquid abstract", "light trails", "ink in water"],
    ("rock", "guitar", "metal", "arctic", "monkeys"): ["concert crowd", "fire", "storm waves", "motorcycle",
                                                       "desert road", "guitar player"],
    ("piano", "sad", "emotional", "love", "two of us", "heathens"): ["rain drops", "flowers bloom", "ocean calm",
                                                                     "candle light", "foggy forest", "lonely street night"],
}
# extra variety mixed into every video
GENERAL = {
    "nature": ["waterfall", "mountain aerial", "forest aerial", "ocean aerial", "desert dunes", "volcano"],
    "city": ["city timelapse night", "traffic timelapse", "skyscraper", "times square", "bridge night"],
    "space": ["earth from space", "stars night sky", "moon", "galaxy"],
    "animals": ["lion", "eagle flying", "horse running", "jellyfish", "wolf", "shark"],
    "sport": ["surfing big wave", "skydiving", "snowboard", "parkour", "f1 car"],
    "abstract": ["smoke abstract", "ink in water", "light rays", "liquid gold", "fire slow motion"],
    "weather": ["lightning storm", "tornado", "snow storm", "rainbow"],
}
HIGH_ENERGY = ["ocean waves crashing", "fireworks", "lightning storm", "city timelapse night", "waterfall",
               "car racing", "explosion slow motion", "crowd jumping"]
LOW_ENERGY = ["clouds timelapse", "flowers bloom", "ocean calm", "forest fog", "stars night sky",
              "rain window", "candle light", "sunset beach"]


def queries_for(track_name: str, energy: float, rnd: random.Random, k: int = 4) -> list[str]:
    """2 genre ideas + 1 energy idea + 1-2 random general categories → varied every video."""
    name = track_name.lower()
    genre: list[str] = []
    for words, ideas in GENRE_QUERIES.items():
        if any(w in name for w in words):
            genre = ideas[:]
            break
    energy_pool = HIGH_ENERGY if energy >= 0.5 else LOW_ENERGY
    cats = rnd.sample(list(GENERAL), 2)
    picks = rnd.sample(genre, min(2, len(genre))) + [rnd.choice(energy_pool)]
    picks += [rnd.choice(GENERAL[c]) for c in cats]
    out = list(dict.fromkeys(picks))
    return out[:k + (0 if genre else 1)]


def genre_tags(track_name: str) -> list[str]:
    name = track_name.lower()
    tags = []
    for words in GENRE_QUERIES:
        for w in words:
            if w in name and " " not in w:
                tags.append("#" + w.replace("-", ""))
    return tags[:3]


def fetch(track_name: str, energy: float, dest: Path, rnd: random.Random, n_clips: int = 10) -> list[Path]:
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
        for source in ("pexels", "pixabay"):           # mix both providers, random result pages
            try:
                raw = cloud_sync._api("GET", f"/api/bot/{source}",
                                      {"q": q, "n": per_q, "page": rnd.randint(1, 4)})
                data = json.loads(raw or b"{}")
            except Exception as exc:  # noqa: BLE001 — B-roll is optional, never fail the video
                log.warning("%s search failed for %r: %s", source, q, exc)
                continue
            found += [dict(c, q=q, src=source) for c in data.get("clips", [])]
    rnd.shuffle(found)
    paths: list[Path] = []
    seen = set()
    for clip in found:
        if len(paths) >= n_clips or clip["id"] in seen:
            continue
        seen.add(clip["id"])
        out = dest / f"{clip.get('src', 'clip')}_{clip['id']}.mp4"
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
    if not found:
        log.info("b-roll: no stock-video key set in the panel -> procedural footage")
    log.info("b-roll: %d clips for %s (%s)", len(paths), track_name, ", ".join(queries))
    return paths
