"""Word times for a recording whose text we know (a voice file uploaded in the panel).

Whisper hears the words and their times; the heard letters are matched to the letters of
the script, so a misheard word still gets a time from its neighbours.
"""
import re
from difflib import SequenceMatcher
from pathlib import Path

from turkish import lower

MODEL = "medium"
MIN_MATCH = 0.75                                            # below this the recording is not this text
MIN_WORD = 0.06


def letters(word: str) -> str:
    return re.sub(r"[^0-9a-zçğıöşü]", "", lower(word).translate(str.maketrans("âîû", "aiu")))


def heard_letters(heard: list[tuple[str, float, float]]) -> tuple[str, list[tuple[float, float]]]:
    text, times = "", []
    for word, start, end in heard:
        w = letters(word)
        step = (end - start) / max(1, len(w))
        times += [(start + k * step, start + (k + 1) * step) for k in range(len(w))]
        text += w
    return text, times


def match(texts: list[str], heard: list[tuple[str, float, float]]) -> list[list[list[float]]]:
    """Lines of the script + heard (word, start, end) → per line [[start, end], …]."""
    heard_text, heard_times = heard_letters(heard)
    words = [letters(w) for t in texts for w in t.split()]
    script = "".join(words)
    known = {}
    for a, b, size in SequenceMatcher(None, script, heard_text, autojunk=False).get_matching_blocks():
        known.update({a + k: heard_times[b + k] for k in range(size)})
    share = len(known) / max(1, len(script))
    if share < MIN_MATCH:
        raise RuntimeError(f"Yüklenen ses bu metinle uyuşmuyor (yüzde {100 * share:.0f} benziyor). Doğru metni seslendirip tekrar yükle.")
    times, at = [], 0
    for w in words:
        start, end = word_time(known, at, len(w))
        start = max(start, times[-1][1] if times else 0.0)  # in order, never empty
        times.append([start, max(end, start + MIN_WORD)])
        at += len(w)
    it = iter(times)
    return [[next(it) for _ in t.split()] for t in texts]


def word_time(known: dict, at: int, n: int) -> tuple[float, float]:
    own = [k for k in range(at, at + n) if k in known]
    if own:
        first, last = own[0], own[-1]
        pace = (known[last][1] - known[first][0]) / (last - first + 1)
        return known[first][0] - (first - at) * pace, known[last][1] + (at + n - 1 - last) * pace
    before = max((t[1] for k, t in known.items() if k < at), default=0.0)
    return before, min((t[0] for k, t in known.items() if k >= at + n), default=before + 0.3)


def hear(audio: Path) -> list[tuple[str, float, float]]:
    from faster_whisper import WhisperModel                 # only installed where films are made
    model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    parts, _ = model.transcribe(str(audio), language="tr", word_timestamps=True, condition_on_previous_text=False)
    return [(w.word, w.start, w.end) for p in parts for w in p.words or []]
