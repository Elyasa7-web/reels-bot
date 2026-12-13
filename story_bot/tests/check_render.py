"""Full trial on GitHub after a code change: login to the Worker + a film of episode 1 with beeps as voice.

Posts nothing, uploads nothing, spends no ElevenLabs or picture quota.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import api  # noqa: E402
import run  # noqa: E402

WORD, STEP = 0.28, 0.36


def main() -> None:
    api.call_json("GET", "story/context")
    print("worker login ok")
    ep = {**json.loads((HERE / "episodes" / "s01e01.json").read_text(encoding="utf-8")), "id": "check", "n": 2,
          "result": {"winner": "KOŞ", "percent": 72, "byAudience": True}}
    voice = run.WORK / "voice"
    voice.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=180:duration=20", str(voice / "beep.mp3")], check=True)
    segs = []
    for ln in ep["lines"]:
        words = [[0.1 + k * STEP, 0.1 + k * STEP + WORD] for k in range(len(ln["text"].split()))]
        segs.append({"file": "beep.mp3", "from": 0, "to": words[-1][1] + 0.1, "words": words})
    (voice / "voice.json").write_text(json.dumps(segs))
    video = run.render(ep, HERE / "episodes" / "s01e01", voice)
    print(f"::notice::video ok, {run.check_video(video):.1f} s, {video.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
