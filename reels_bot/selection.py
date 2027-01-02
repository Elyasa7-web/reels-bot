"""Choosing WHICH song and WHERE in it the video starts.

Priority for each video:
  1. command line:  --song "name" --start 1:05
  2. queue.txt:     first non-comment line  "song name | 1:05 | theme | rings | balls=two-balls | shape=hexagon
                    | mode=heavy | seconds=50 | speed=1.18"  (every field after the name is optional)
                    (the line is removed once the video is made)
  3. random song from music/, using its start time from cues.json if present,
     otherwise the loudest part (chorus / drop) is detected automatically.
"""
import json
from dataclasses import dataclass, replace
from pathlib import Path

import audio


@dataclass(frozen=True)
class Pick:
    track: Path
    start: float | None        # seconds in the ORIGINAL song; None = auto-detect
    theme: str | None = None
    rings: int | None = None
    from_queue_line: str | None = None
    balls: str | None = None      # single / two-balls / growing
    shape: str | None = None      # circle / square / pentagon / hexagon / octagon
    mode: str | None = None       # classic / heavy / anti-gravity / sideways / zero-g
    seconds: float | None = None  # video length
    speed: float | None = None    # 1.0 normal, 1.18 sped up
    start_fixed: bool = False     # start typed by the user: never replaced by YouTube data


OLD_LENGTH_S = 40.0   # the former standard length, stored in many queue lines: means "the normal length" now
EXTRA_KEYS = {"balls", "shape", "mode", "seconds", "speed"}


def parse_extras(parts: list[str]) -> dict:
    """'key=value' fields of a queue line -> Pick keyword arguments (unknown keys ignored)."""
    out = {}
    for part in parts:
        key, _, value = part.partition("=")
        key, value = key.strip().lower(), value.strip()
        if key in EXTRA_KEYS and value and value != "rastgele":
            out[key] = float(value) if key in ("seconds", "speed") else value
    if out.get("seconds") == OLD_LENGTH_S:
        del out["seconds"]
    return out


def parse_time(text: str) -> float:
    """'75', '1:15', '01:15.5', '0:01:15' -> seconds."""
    text = text.strip()
    secs = 0.0
    for part in text.split(":"):
        secs = secs * 60 + float(part)
    if secs < 0:
        raise ValueError(f"negative time: {text}")
    return secs


def find_track(music_dir: Path, query: str) -> Path:
    """Exact path, exact file name, or case-insensitive partial name match."""
    p = Path(query)
    if p.is_file():
        return p
    tracks = audio.list_tracks(music_dir)
    q = query.lower().strip()
    exact = [t for t in tracks if t.name.lower() == q or t.stem.lower() == q]
    if exact:
        return exact[0]
    partial = [t for t in tracks if q in t.stem.lower()]
    if len(partial) == 1:
        return partial[0]
    if not partial:
        raise SystemExit(f"Şarkı bulunamadı: '{query}'. music/ klasöründeki dosyalar: "
                         + ", ".join(t.name for t in tracks[:20]))
    raise SystemExit(f"'{query}' birden fazla şarkıyla eşleşti: " + ", ".join(t.name for t in partial))


def load_cues(path: Path) -> dict[str, float]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text("utf-8"))
    return {k.lower(): parse_time(str(v)) for k, v in raw.items() if not k.startswith("_")}


def cue_for(track: Path, cues: dict[str, float]) -> float | None:
    return cues.get(track.name.lower(), cues.get(track.stem.lower()))


def next_from_queue(queue: Path, music_dir: Path, skip: frozenset = frozenset()) -> Pick | None:
    if not queue.exists():
        return None
    for line in queue.read_text("utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = [x.strip() for x in s.split("|")]
        try:
            track = find_track(music_dir, parts[0])
        except SystemExit as e:     # song not uploaded yet: keep the line, try the next one
            print(f"Kuyruk atlandı: {e}", flush=True)
            continue
        if track.name in skip:      # damaged file: its line stays for when it is uploaded again
            continue
        start = parse_time(parts[1]) if len(parts) > 1 and parts[1] else None
        theme = parts[2] if len(parts) > 2 and parts[2] else None
        rings = int(parts[3]) if len(parts) > 3 and parts[3] else None
        return Pick(track, start, theme, rings, from_queue_line=line, start_fixed=start is not None,
                    **parse_extras(parts[4:]))
    return None


def consume_queue_line(queue: Path, line: str) -> None:
    lines = queue.read_text("utf-8").splitlines()
    if line in lines:
        lines.remove(line)
    queue.write_text("\n".join(lines) + "\n", "utf-8")


def choose(cfg: dict, root: Path, song: str | None, start: str | None,
           skip: frozenset = frozenset()) -> Pick:
    music_dir = root / cfg["music_dir"]
    cues = load_cues(music_dir / "cues.json")
    if song:
        track = find_track(music_dir, song)
        return Pick(track, parse_time(start) if start else cue_for(track, cues), start_fixed=bool(start))
    queued = next_from_queue(root / "queue.txt", music_dir, skip)
    if queued:                    # no start in the queue line: use the song's viral cue
        return queued if queued.start is not None else replace(queued, start=cue_for(queued.track, cues))
    track = audio.pick_track(music_dir, root / cfg["history_file"], cfg["avoid_repeat_last"], skip)
    return Pick(track, parse_time(start) if start else cue_for(track, cues))
