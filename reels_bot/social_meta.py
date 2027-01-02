"""Platform-specific titles, captions and tags for each video.

Each platform rewards different things, so one caption does not fit all:
  Instagram Reels  - SHORT: one mood line + the song + 5 hashtags (what the big accounts
                     in this niche post); the comment question goes into `first_comment`.
  YouTube Shorts   - searchable title without hashtags and a long description with the
                     story read. No hidden tags: they barely matter for discovery, and
                     most rival ball videos keep hashtags out of the title too.
  TikTok           - the same short caption as Instagram.
The result is written next to the video as <name>.social.json and read by
publish_social.py. The plain <name>.txt caption stays for the phone panel.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

ACCOUNT = "@whisperr.music"
IG_MAX_TAGS = 5
YT_TITLE_MAX = 95                 # API limit is 100; publish_social cuts at 95
IG_CAPTION_MAX = 2200
TT_CAPTION_MAX = 2200
YT_DESC_MAX = 4800                # API limit is 5000 bytes

SHORT_TAGS = ["#satisfying", "#oddlysatisfying", "#ballsimulation", "#fyp", "#viral"]
# One short, relatable line on top of the post: it sets the song's mood instead of
# explaining the video (the searchable words live in the hashtags and on YouTube).
MOOD_LINES = [
    "this one hits different at night 🌙",
    "put your headphones on for this one 🎧",
    "the drop at the end got me 😮‍💨",
    "for the ones who still replay this song 🔁",
    "this song never gets old ✨",
    "watch it hit 0 on the beat 🔥",
    "this is your sign to turn the volume up 🔊",
    "tell me this isn't the most satisfying thing today 😮",
    "that sync tho 🤯",
    "a little calm for your feed 🌊",
    "the breakout on the beat… 🫠",
    "some songs just feel like a memory 💭",
    "late night loop 🌙",
    "this song lives in my head rent free 🎶",
    "pov: you found the perfect song again 🎧",
    "wait for the last second ⏳",
    "it's the timing for me 🎯",
    "this one is for the car rides 🚗",
    "headphones on, world off 🎧",
    "every ring on the beat 🥁",
]
BASE_YT_HASHTAGS = ["#shorts", "#satisfying", "#ballsimulation"]
# Every post asks for the next song: comments push reach, and the answers fill the queue.
SONG_ASKS = [
    "🎶 Did you know this one? Write the next song in the comments 👇",
    "🎶 Drop the next song in the comments 👇",
    "🎶 Next song? You choose — comment below 👇",
]
IG_CTAS = [
    f"Follow {ACCOUNT} for a new loop every day 🎧",
    "Send this to someone who needs it 🔁",
    "Save it for later 📌",
]
YT_CTAS = [
    "Subscribe for a new satisfying ring escape every day 🔔",
    "Send this to someone who needs it 🔁",
]


# upload leftovers in file names: "[9o0pXI5jkyg]", "(Official Music Video)", "Official MV", "(Lyrics)"
_JUNK_WORDS = r"(?:official|music video|lyrics?|lyric video|visuali[sz]er|audio|video|mv|hd|4k|monstercat)"
_JUNK = [re.compile(r"\s*\[[\w-]{11}\]\s*$"),
         re.compile(rf"\s*[\(\[](?![^)\]]*(?:remix|sped up|slowed|live|cover))[^)\]]*\b{_JUNK_WORDS}\b[^)\]]*[\)\]]", re.I),
         re.compile(r"\s+official\s+(?:music\s+video|lyric\s+video|video|audio|mv)\s*$", re.I)]


def clean_song(stem: str) -> str:
    """The song's name as people write it; the file name itself when nothing would be left."""
    name = stem
    for junk in _JUNK:
        name = junk.sub("", name)
    name = re.sub(r"\bofficial (?=sped up|slowed)", "", name, flags=re.I)
    return re.sub(r"\s{2,}", " ", name).strip(" -_") or stem


def _song_label(track_stem: str, speed: float) -> str:
    return clean_song(track_stem) + (" (Sped Up)" if speed != 1.0 else "")


def _dedupe(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(t for t in tags if t))


# The title asks and does not tell: the biggest ball channel uses one question ("Which song is
# the bouncing ball playing?") for its 20-50 million view Shorts. The song's name is in the
# description and at the end of the video.
YT_TITLES = [
    "Do You Know This Song? 🎵 Ball vs {rings} {shape}Rings",
    "Can You Guess the Song? 🎵 {rings} {shape}Rings Escape",
    "Which Song Is Breaking These {rings} {shape}Rings? 🎧",
    "Name This Song Before the Ball Escapes {rings} {shape}Rings 😮",
]
YT_TITLES_TWO = [
    "Do You Know This Song? 🎵 2 Balls vs {rings} {shape}Rings",
    "Can You Guess the Song? 🎵 2 Balls, {rings} {shape}Rings",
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
    `episode` numbers the series ("Part 12") so viewers binge the others;
    `story` is a long read (stories.py) that keeps people on the post while it loops."""
    song = _song_label(track_stem, speed)
    day = f"Part {episode} · " if episode else ""
    short = f"{day}{rnd.choice(MOOD_LINES)}\n{song}\n\n{' '.join(SHORT_TAGS[:IG_MAX_TAGS])}"
    yt_hashtags = _dedupe(BASE_YT_HASHTAGS + genre_tags[:2])
    title = rnd.choice(YT_TITLES_TWO if balls > 1 else YT_TITLES).format(rings=rings, shape=_shape_word(shape))
    info = f"🎵 {song}\n🎯 {rings} {_shape_word(shape).lower()}rings"
    ask = rnd.choice(SONG_ASKS)
    return {
        "instagram": {"caption": short[:IG_CAPTION_MAX]},
        # posted by the bot right after publishing (pin it in the app) — keeps the caption clean
        "first_comment": f"{ask}\n{rnd.choice(IG_CTAS)}",
        "youtube": {
            "title": f"{title}{f' · Part {episode}' if episode else ''}"[:YT_TITLE_MAX],
            "description": _assemble([hook, info, f"{ask}\n{rnd.choice(YT_CTAS)}", " ".join(yt_hashtags)],
                                     YT_DESC_MAX, story, 1),
            "categoryId": "24",                          # Entertainment
        },
        "tiktok": {"caption": short[:TT_CAPTION_MAX]},
    }


def write(path: Path, meta: dict) -> None:
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


def read(path: Path) -> dict | None:
    return json.loads(path.read_text("utf-8")) if path.exists() else None
