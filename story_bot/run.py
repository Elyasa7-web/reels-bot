"""One job of the story bot, started by a button in the panel (GitHub Actions: story.yml).

  python run.py make            writes, records, draws and renders the next episode (nothing is posted)
  python run.py publish ID      posts a finished episode to Instagram
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import api
from build_film import build
from draw_scenes import cast_pictures, draw_all
from narrate import narrate
from write_story import write_episode, write_season

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
HYPERFRAMES = "hyperframes@0.10.40"
REPO = os.environ.get("GITHUB_REPOSITORY", "Elyasa7-web/reels-bot")
SERIES = "KARAR HATTI"
TAGS = "#kararhattı #hikaye #gerilim #gizem #korkuhikayeleri #interaktifhikaye #reels #keşfet"
SECONDS = (40, 175)


def sh(*cmd: str) -> str:
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, text=True, encoding="utf-8").stdout


# ------------------------------------------------------------------ make
def next_episode(ctx: dict) -> tuple[dict, dict]:
    """The season and its next episode (with id and running number n)."""
    last, result = ctx.get("last"), ctx.get("result")
    first = json.loads((HERE / "seasons" / "s01.json").read_text(encoding="utf-8"))
    if not last:                                            # the first episode is written by hand
        api.call("PUT", "story/season", first)
        ep = json.loads((HERE / "episodes" / "s01e01.json").read_text(encoding="utf-8"))
        return first, {**ep, "id": "s01e01", "n": 1}
    if not result:
        raise RuntimeError("Panelde karar seçilmemiş.")
    season, last_season, k = ctx.get("season") or first, int(last["id"][1:3]), int(last["id"][4:]) + 1
    if season["n"] != last_season:                          # the new season was planned, but its first episode failed
        k = 1
    elif k > len(season["plan"]):
        season, k = write_season(season, result["winner"]), 1
        api.call("PUT", "story/season", season)
    ep = write_episode(season, k, ctx["episodes"], result)
    return season, {**ep, "id": f"s{season['n']:02d}e{k:02d}", "n": last["n"] + 1, "result": result}


def caption(ep: dict) -> str:
    a, b = ep["choices"]
    return (f"{SERIES} | {ep['n']}. Bölüm: {ep['title']}\n\n{ep['question']}\n\n"
            f"{a} ya da {b}? Yorumlara tek kelime yaz, hikâye oradan devam etsin.\n"
            f"Devamını kaçırmamak için takip et.\n\nGörüntü ve ses yapay zekâ ile hazırlandı.\n\n{TAGS}")


def first_comment(ep: dict) -> str:
    return f"{ep['choices'][0]} ya da {ep['choices'][1]}? Tek kelimeyle yaz, kişi başı bir oy 👇"


def render(ep: dict, pictures: Path, voice: Path) -> Path:
    project = WORK / "film"
    shutil.copytree(pictures, project / "assets" / "v", dirs_exist_ok=True)
    (project / "meta.json").write_text('{"id":"story","name":"story"}')
    (project / "hyperframes.json").write_text('{"paths":{"assets":"assets"}}')
    build(ep, voice, HERE / "sfx", project)
    subprocess.run([shutil.which("npx"), "--yes", HYPERFRAMES, "render", "--fps", "30", "-o", "raw.mp4"], cwd=project, check=True)
    out = WORK / f"{ep['id']}.mp4"
    sh("ffmpeg", "-v", "error", "-y", "-i", str(project / "raw.mp4"), "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-maxrate", "6M",
       "-bufsize", "12M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out))
    return out


def check_video(path: Path) -> float:
    info = json.loads(sh("ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path)))
    seconds, kinds = float(info["format"]["duration"]), {s["codec_type"] for s in info["streams"]}
    if kinds != {"video", "audio"} or not SECONDS[0] <= seconds <= SECONDS[1]:
        raise RuntimeError(f"Video hatalı çıktı ({seconds:.0f} sn, {kinds}).")
    return seconds


def upload(ep: dict, video: Path) -> int:
    """Puts the film into a GitHub release (tag story-…; the music bot only looks at v-…)."""
    tag = f"story-{ep['id']}"
    subprocess.run(["gh", "release", "delete", tag, "-R", REPO, "--yes", "--cleanup-tag"], capture_output=True)   # an older try
    sh("gh", "release", "create", tag, str(video), "-R", REPO, "--title", f"{SERIES} {ep['n']}", "--notes", ep["title"], "--prerelease", "--latest=false")
    return int(sh("gh", "api", f"repos/{REPO}/releases/tags/{tag}", "--jq", ".assets[0].id"))


def make() -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    ctx = api.call_json("GET", "story/context")
    api.status("Hikâye yazılıyor… (1/4)", busy=True)
    season, ep = next_episode(ctx)
    n = ep["n"]
    api.status(f"{n}. bölüm seslendiriliyor… (2/4)", busy=True)
    narrate(ep, season["cast"], WORK / "voice")
    api.status(f"{n}. bölümün resimleri çiziliyor… (3/4)", busy=True)
    ready, pictures = HERE / "episodes" / ep["id"], WORK / "pictures"
    if ready.is_dir():                                      # pictures that were made by hand
        pictures = ready
        cast_pictures(season, ep["style"])
    else:
        draw_all(ep, season, pictures)
    api.status(f"{n}. bölümün videosu hazırlanıyor… (4/4)", busy=True)
    video = render(ep, pictures, WORK / "voice")
    seconds = check_video(video)
    meta = {k: ep[k] for k in ("id", "n", "title", "choices", "summary")}
    api.call("PUT", "story/episode", {**meta, "asset": upload(ep, video), "caption": caption(ep), "seconds": round(seconds), "episode": ep}, id=ep["id"])
    api.status(f"{n}. bölüm hazır. İzle, beğenirsen Paylaş'a bas.")


# ------------------------------------------------------------------ publish
def post(ep: dict) -> str:
    url = f"{api.worker_url()}/pub/v/{int(ep['asset'])}.mp4"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=0-99", "User-Agent": "story-bot"}), timeout=60) as r:
        r.read()                                            # Instagram must be able to open it
    made = api.call_json("POST", "social/ig-create", {"video_url": url, "caption": ep["caption"], "thumb_offset": 1200})
    if not made.get("id"):
        raise RuntimeError("Instagram hesabı bağlı değil.")
    for _ in range(60):
        time.sleep(10)
        st = api.call_json("GET", "social/ig-status", id=made["id"])
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram videoyu kabul etmedi: {st.get('status')}")
    else:
        raise RuntimeError("Instagram videoyu 10 dakikada işleyemedi.")
    try:
        return api.call_json("POST", "social/ig-publish", {"id": made["id"]}, retry=False)["media_id"]
    except (api.ApiError, KeyError) as e:
        raise RuntimeError(f"Instagram cevap vermedi. Tekrar basmadan önce hesabına bak, video yayında olabilir. ({e})") from e


def publish(ep_id: str) -> None:
    ep = api.call_json("GET", "story/episode", id=ep_id)
    if ep["status"] != "ready":
        raise RuntimeError("Bu bölüm zaten paylaşılmış.")
    media, note = post(ep), ""
    api.call("PUT", "story/published", {"media_id": media}, id=ep_id)
    try:
        api.call("POST", "social/ig-comment", {"media_id": media, "message": first_comment(ep)}, retry=False)
    except api.ApiError as e:                               # the video is live, only the comment is missing
        print("first comment:", e)
        note = " İlk yorum yazılamadı, istersen kendin yaz."
    api.status(f"{ep['n']}. bölüm Instagram'da yayında.{note} Yorumlar gelince kararı buradan seç.")


def main() -> None:
    try:
        make() if sys.argv[1] == "make" else publish(sys.argv[2])
    except Exception as e:
        text = str(e)
        if "daily free allocation" in text:
            text = "Bugünkü ücretsiz çizim ve yazı hakkı bitti. Gece 03:00'ten sonra tekrar dene."
        api.status(f"Olmadı: {text[:400]}", error=True)
        raise


if __name__ == "__main__":
    main()
