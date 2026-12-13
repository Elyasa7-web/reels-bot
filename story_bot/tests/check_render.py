"""Full trial on GitHub after a code change: login to the Worker, word times of a real recording,
the cover and the film of episode 1. Posts nothing, uploads nothing, spends no quota.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import align  # noqa: E402
import api  # noqa: E402
import run  # noqa: E402

READY = HERE / "episodes" / "s01e01"
MAX_OFF = 0.25                                              # seconds a word may start too early or late, on average


def check_word_times(ep: dict) -> None:
    """The recording of episode 1 came with exact times: does listening find the same ones?"""
    voice = json.loads((READY / "voice.json").read_text(encoding="utf-8"))
    pairs = [(ln, v) for ln, v in zip(ep["lines"], voice) if v["file"] == "vote.mp3"]
    found = align.match([ln["text"] for ln, _ in pairs], align.hear(READY / "vote.mp3"))
    off = [abs(a[0] - b[0]) for line, (_, v) in zip(found, pairs) for a, b in zip(line, v["words"])]
    print(f"::notice::word times: {sum(off) / len(off):.2f} s off on average, {max(off):.2f} s at most")
    assert sum(off) / len(off) < MAX_OFF, off


def main() -> None:
    api.call_json("GET", "story/context")
    print("worker login ok")
    ep = {**json.loads((HERE / "episodes" / "s01e01.json").read_text(encoding="utf-8")), "id": "check", "n": 1}
    check_word_times(ep)
    cover = run.render_cover(ep, READY)
    video = run.render(ep, READY, READY)
    print(f"::notice::video ok, {run.check_video(video):.1f} s, {video.stat().st_size / 1e6:.0f} MB, cover {cover.stat().st_size / 1e3:.0f} KB")


if __name__ == "__main__":
    main()
