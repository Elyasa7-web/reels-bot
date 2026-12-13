"""Voices of an episode, with the time of every word.

With a working ElevenLabs key the bot records by itself (narrate). Otherwise the owner makes
the recordings on elevenlabs.io and uploads them in the panel (scripts, from_uploads).

Every speaker is recorded in ONE request, so the tone stays the same from line to
line; the recording is then cut into lines with the character times that come back.
"""
import base64
import json
import re
from pathlib import Path

import align
import api

# "Emin Efendi - Storyteller": deep, calm, made for dark stories
NARRATOR = {"name": "Emin Efendi - Storyteller", "voice": "2olWvHmrPO1obgZX9ivZ", "tag": "[ominous, slow] "}
CHILD = {"name": "Mochi", "voice": "kIC4kfVqgGXGVwgAx81Z", "tag": "[childlike voice] [whispers] "}
ADULT = {"name": "Mehmet Arpali - Documentary TR", "voice": "EuXxf1RPMiSQu5kjqwZR", "tag": "[whispers] "}
MODELS = ("eleven_v4", "eleven_multilingual_v2")           # the second one if the plan doesn't have the first
TAGS = {"eleven_v4"}                                       # only this one understands [tags]
SETTINGS = {"stability": 0.5, "similarity_boost": 0.8}
BREAK = "\n\n"


def voice_of(who: str, cast: dict) -> dict:
    if who == "n":
        return NARRATOR
    return CHILD if cast.get(who, {}).get("voice") == "child" else ADULT


def script(texts: list[str], tag: str) -> tuple[str, list[int]]:
    """The text to speak and the position where every line starts in it."""
    text, starts = tag, []
    for k, line in enumerate(texts):
        text += BREAK if k else ""
        starts.append(len(text))
        text += line
    return text, starts


def cut(texts: list[str], starts: list[int], align: dict) -> list[dict]:
    """Line → {from, to, words: [[start, end], …]} from the character times."""
    a, b = align["character_start_times_seconds"], align["character_end_times_seconds"]
    if len(a) != starts[-1] + len(texts[-1]):
        raise ValueError(f"{len(a)} character times for {starts[-1] + len(texts[-1])} characters")
    lines = [[[a[s + m.start()], b[s + m.end() - 1]] for m in re.finditer(r"\S+", t)] for s, t in zip(starts, texts)]
    return segments(lines)


def segments(lines: list[list[list[float]]]) -> list[dict]:
    """Word times per line → the piece of the recording that belongs to each line."""
    out = []
    for k, words in enumerate(lines):
        before = lines[k - 1][-1][1] if k else 0.0
        after = lines[k + 1][0][0] if k + 1 < len(lines) else words[-1][1] + 0.3
        out.append({"from": max(before, words[0][0] - 0.1), "to": max(words[-1][1], min(after, words[-1][1] + 0.25)), "words": words})
    return out


def record(texts: list[str], who: dict) -> tuple[bytes, list[dict]]:
    error = None
    for model in MODELS:
        text, starts = script(texts, who["tag"] if model in TAGS else "")
        try:
            r = api.call_json("POST", "ai/speak", {"text": text, "voice": who["voice"], "model": model, "settings": SETTINGS})
            return base64.b64decode(r["audio_base64"]), cut(texts, starts, r["alignment"])
        except api.ApiError as e:
            error = error or e
            if not re.search(r"model", str(e), re.I):      # no credits, wrong key…: the other model fails too
                break
    raise error


def speakers(ep: dict) -> dict[str, list[str]]:
    return {who: [ln["text"] for ln in ep["lines"] if ln["who"] == who] for who in dict.fromkeys(ln["who"] for ln in ep["lines"])}


def scripts(ep: dict, cast: dict) -> list[dict]:
    """What the owner copies to elevenlabs.io: one text per speaker."""
    chosen = {who: voice_of(who, cast) for who in speakers(ep)}
    return [{"who": who, "voice": chosen[who]["name"], "text": script(texts, chosen[who]["tag"])[0]} for who, texts in speakers(ep).items()]


def narrate(ep: dict, cast: dict, out: Path) -> None:
    write_voice(ep, out, lambda who, texts: record(texts, voice_of(who, cast)))


def from_uploads(ep: dict, out: Path) -> None:
    def uploaded(who: str, texts: list[str]) -> tuple[bytes, list[dict]]:
        audio = api.call("GET", "story/audio", id=ep["id"], who=who)
        path = out / f"{who}.mp3"
        path.write_bytes(audio)
        return audio, segments(align.match(texts, align.hear(path)))
    write_voice(ep, out, uploaded)


def write_voice(ep: dict, out: Path, source) -> None:
    """Writes <who>.mp3 and voice.json: one {file, from, to, words} per line."""
    out.mkdir(parents=True, exist_ok=True)
    voice = [None] * len(ep["lines"])
    for who, texts in speakers(ep).items():
        audio, segs = source(who, texts)
        (out / f"{who}.mp3").write_bytes(audio)
        for i, seg in zip([i for i, ln in enumerate(ep["lines"]) if ln["who"] == who], segs):
            voice[i] = {"file": f"{who}.mp3", **seg}
    (out / "voice.json").write_text(json.dumps(voice), encoding="utf-8")
