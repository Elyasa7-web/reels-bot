"""Platform-specific titles, captions and tags for each video.

Each platform rewards different things, so one caption does not fit all:
  Instagram Reels  - hook + song + call to action; Instagram shows at most 5 hashtags.
  YouTube Shorts   - searchable title (<=100 chars, ends with #shorts), a fuller
                     description, and hidden keyword tags (<=500 chars in total).
  TikTok           - short punchy caption, 3-5 hashtags incl. #fyp.
The result is written next to the video as <name>.social.json and read by
publish_social.py. The plain <name>.txt caption stays for the phone panel.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

ACCOUNT = "@whisperr.music"
IG_MAX_TAGS = 5
YT_TITLE_MAX = 100
IG_CAPTION_MAX = 2200
TT_CAPTION_MAX = 2200
YT_DESC_MAX = 4800                # API limit is 5000 bytes
YT_TAGS_MAX_CHARS = 480          # API limit is 500; keep a margin for separators

BASE_IG = ["#satisfying", "#ballsimulation", "#reels", "#oddlysatisfying"]
BASE_TT = ["#fyp", "#satisfying", "#ballsimulation", "#music"]
BASE_YT_HASHTAGS = ["#shorts", "#satisfying", "#ballsimulation"]
YT_KEYWORDS = [
    "ball simulation", "ring escape", "satisfying", "oddly satisfying", "bouncing ball",
    "physics simulation", "satisfying video", "music visualizer", "sped up", "shorts",
]
# Every post asks for the next song: comments push reach, and the answers fill the queue.
SONG_ASKS = [
    "🎶 Which song should be next? Write it in the comments 👇",
    "🎶 Drop the next song in the comments 👇",
    "🎶 Next song? You choose — comment below 👇",
]
TT_SONG_ASKS = ["which song next? comment 👇", "drop the next song 👇", "you pick the next song 👇"]
IG_CTAS = [
    f"Follow {ACCOUNT} for a new loop every day 🎧",
    "Send this to someone who needs it 🔁",
    "Save it for later 📌",
]
TT_CTAS = ["follow for daily loops 🎧", "wait for it… 👀", "send it to a friend 🔁"]
YT_CTAS = [
    "Subscribe for a new satisfying ring escape every day 🔔",
    "Send this to someone who needs it 🔁",
]


def _song_label(track_stem: str, speed: float) -> str:
    return track_stem + (" (Sped Up)" if speed != 1.0 else "")


def _dedupe(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(t for t in tags if t))


def _fit_title(hook: str, song: str) -> str:
    """'<Hook> | <song> #shorts', trimmed so it never exceeds the YouTube limit."""
    suffix = " #shorts"
    title = f"{hook} | {song}{suffix}"
    if len(title) <= YT_TITLE_MAX:
        return title
    room = YT_TITLE_MAX - len(suffix) - len(hook) - 4
    return f"{hook} | {song[:max(room, 0)].rstrip()}…{suffix}"[:YT_TITLE_MAX]


def _yt_tags(song: str, genre_words: list[str], shape: str = "circle") -> list[str]:
    extra = [f"{shape} rings", f"{shape} ball escape"] if shape != "circle" else []
    tags, used = [], 0
    for t in _dedupe([song.lower()] + extra + genre_words + YT_KEYWORDS):
        if used + len(t) + 1 > YT_TAGS_MAX_CHARS:
            break
        tags.append(t)
        used += len(t) + 1
    return tags


# Searchable YouTube titles: the words people type ("satisfying", "ball", "rings")
# come first, the song name follows so song searches find the video too.
YT_TITLES = [
    "Ball Escapes {rings} {shape}Rings 🤯",
    "Can This Ball Break {rings} {shape}Rings?",
    "{rings} {shape}Rings vs 1 Bouncing Ball 😮",
    "Satisfying Ball Escape: {rings} {shape}Rings",
]
YT_TITLES_TWO = [
    "2 Balls vs {rings} {shape}Rings 🤯",
    "Can 2 Balls Break {rings} {shape}Rings?",
    "Two Bouncing Balls Escape {rings} {shape}Rings 😮",
]


def _shape_word(shape: str) -> str:
    return "" if shape in ("", "circle") else shape.capitalize() + " "


def _story_block(story: dict | None, budget: int) -> str:
    """'Title + text' trimmed at a sentence end so the caption fits the platform limit."""
    if not story or budget < 120:
        return ""
    block = f"{story['title']}\n{story['text']}"
    if len(block) <= budget:
        return block
    cut = block[:budget].rsplit(". ", 1)[0]
    return cut + "." if len(cut) > 80 else ""


def _assemble(parts: list[str], limit: int, story: dict | None, at: int) -> str:
    """Join non-empty parts; the story goes in at index `at` with whatever room is left."""
    base = "\n\n".join(p for p in parts if p)
    block = _story_block(story, limit - len(base) - 4)
    if block:
        parts = parts[:at] + [block] + parts[at:]
    return "\n\n".join(p for p in parts if p)[:limit]


def build(hook: str, track_stem: str, speed: float, rings: int,
          genre_tags: list[str], rnd: random.Random, episode: int | None = None,
          shape: str = "circle", story: dict | None = None, balls: int = 1) -> dict:
    """Return {'instagram': {...}, 'youtube': {...}, 'tiktok': {...}} for one video.
    `episode` numbers the daily series ("Day 12") so viewers binge the others;
    `story` is a long read (stories.py) that keeps people on the post while it loops."""
    song = _song_label(track_stem, speed)
    day = f"Day {episode} · " if episode else ""
    genre_words = [t.lstrip("#") for t in genre_tags]
    ig_tags = _dedupe(genre_tags[:2] + BASE_IG)[:IG_MAX_TAGS]
    tt_tags = _dedupe(BASE_TT[:1] + genre_tags[:1] + BASE_TT[1:])[:5]
    yt_hashtags = _dedupe(BASE_YT_HASHTAGS + genre_tags[:2])
    title = rnd.choice(YT_TITLES_TWO if balls > 1 else YT_TITLES).format(rings=rings, shape=_shape_word(shape))
    info = f"🎵 {song}\n🎯 {rings} {_shape_word(shape).lower()}rings"
    ask = rnd.choice(SONG_ASKS)
    return {
        "instagram": {
            "caption": _assemble([f"{day}{hook}", info, f"{ask}\n{rnd.choice(IG_CTAS)}", " ".join(ig_tags)],
                                 IG_CAPTION_MAX, story, 2),
        },
        "youtube": {
            "title": _fit_title(f"{day}{title}", song),
            "description": _assemble([hook, info, f"{ask}\n{rnd.choice(YT_CTAS)}", " ".join(yt_hashtags)],
                                     YT_DESC_MAX, story, 1),
            "tags": _yt_tags(song, genre_words, shape),
            "categoryId": "24",                          # Entertainment
        },
        "tiktok": {
            "caption": _assemble([f"{day}{hook} 🎵 {song}", f"{rnd.choice(TT_SONG_ASKS)} {rnd.choice(TT_CTAS)}",
                                  " ".join(tt_tags)], TT_CAPTION_MAX, story, 1),
        },
    }


def write(path: Path, meta: dict) -> None:
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


def read(path: Path) -> dict | None:
    return json.loads(path.read_text("utf-8")) if path.exists() else None
