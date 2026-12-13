"""One job of the story bot, started by a button in the panel (GitHub Actions: story.yml).

  python run.py make            writes the next episode; with a voice it also makes the film (nothing is posted)
  python run.py film ID         makes the film from the recordings the owner uploaded
  python run.py publish ID      posts a finished episode to Instagram and YouTube (only where it is missing)
  python run.py captions        rewrites the description of hand-written episodes that still wait for Paylaş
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
import youtube
from build_film import build
from cover import write_cover
from draw_scenes import cast_pictures, draw_all
from narrate import from_uploads, narrate, scripts
from write_story import write_episode, write_season

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
HYPERFRAMES = "hyperframes@0.10.40"
REPO = os.environ.get("GITHUB_REPOSITORY", "Elyasa7-web/reels-bot")
SERIES = "KARAR HATTI"
TAGS = ("hikaye", "interaktifhikaye", "kararhattı")         # plus two of the episode: Instagram counts at most 5
SECONDS = (30, 175)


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


def caption(ep: dict, follow: str = "Takip et") -> str:
    """Headline, two short paragraphs, the vote, what comes next, five tags."""
    (a, b), last = ep["choices"], ep.get("last")            # the last vote of a season picks the next story
    ask, then = ("Sıradaki hikâye hangisi olsun?", "yeni hikâye o olur") if last else ("Sen olsan ne yapardın?", "hikâye oradan devam eder")
    coming = "Yeni hikâye" if last else f"{ep['n'] + 1}. bölüm"
    tags = " ".join(f"#{t}" for t in dict.fromkeys([*ep["tags"], *TAGS]))
    return "\n\n".join([
        f"{ep['hook']} | Karar Hattı {ep['n']}",
        "\n".join(ep["teaser"]),
        f"{ask}\nYorumlara tek kelime yaz: {a} ya da {b}.\nÇoğunluk hangisini yazarsa, {then}.",
        f"{coming} yakında. {follow}, kaçırma.\n{tags}",
        "Görüntü ve ses yapay zekâ ile hazırlandı. Ses: elevenlabs.io"])


def first_comment(ep: dict) -> str:
    return f"{ep['choices'][0]} ya da {ep['choices'][1]}? Tek kelimeyle yaz, kişi başı bir oy 👇"


def hyperframes(project: Path) -> Path:
    (project / "meta.json").write_text('{"id":"story","name":"story"}')
    (project / "hyperframes.json").write_text('{"paths":{"assets":"assets"}}')
    subprocess.run([shutil.which("npx"), "--yes", HYPERFRAMES, "render", "--fps", "30", "-o", "raw.mp4"], cwd=project, check=True)
    return project / "raw.mp4"


def render_cover(ep: dict, pictures: Path) -> Path:
    project, out = WORK / "cover", WORK / f"{ep['id']}.jpg"
    write_cover(ep, pictures, project)
    sh("ffmpeg", "-v", "error", "-y", "-ss", "0.5", "-i", str(hyperframes(project)), "-frames:v", "1", "-q:v", "2", str(out))
    return out


def render(ep: dict, pictures: Path, voice: Path) -> Path:
    project = WORK / "film"
    shutil.copytree(pictures, project / "assets" / "v", dirs_exist_ok=True)
    build(ep, voice, HERE / "sfx", project)
    raw = hyperframes(project)
    out = WORK / f"{ep['id']}.mp4"
    sh("ffmpeg", "-v", "error", "-y", "-i", str(raw), "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-maxrate", "6M",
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


def save(ep: dict, **more) -> None:
    meta = {k: ep[k] for k in ("id", "n", "title", "choices", "summary")}
    api.call("PUT", "story/episode", {**meta, **more, "caption": caption(ep), "episode": ep}, id=ep["id"])


def get_voice(ep: dict, season: dict, has_key: bool) -> bool:
    """False: the owner has to record this one on elevenlabs.io."""
    ready = HERE / "episodes" / ep["id"]
    if (ready / "voice.json").exists():                     # recorded by hand
        shutil.copytree(ready, WORK / "voice", ignore=shutil.ignore_patterns("*.jpg"))
        return True
    if not has_key:
        return False
    api.status(f"{ep['n']}. bölüm seslendiriliyor…", busy=True)
    try:
        narrate(ep, season["cast"], WORK / "voice")
        return True
    except api.ApiError as e:                               # e.g. the free plan doesn't give library voices to bots
        print("voice:", e)
        return False


def make() -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    ctx = api.call_json("GET", "story/context")
    api.status("Hikâye yazılıyor…", busy=True)
    season, ep = next_episode(ctx)
    if get_voice(ep, season, bool(ctx.get("voice"))):
        film(ep, season)
        return
    save(ep, status="voice", scripts=scripts(ep, season["cast"]))
    api.status(f"{ep['n']}. bölüm yazıldı. Şimdi sıra sende: metni seslendirip yükle.")


def film_from_uploads(ep_id: str) -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    saved = api.call_json("GET", "story/episode", id=ep_id)
    if saved["status"] != "voice":
        raise RuntimeError("Bu bölüm ses beklemiyor.")
    ep = saved["episode"]
    api.status(f"{ep['n']}. bölümün sesi yazıyla eşleştiriliyor…", busy=True)
    from_uploads(ep, WORK / "voice")
    film(ep, api.call_json("GET", "story/context")["season"])


def film(ep: dict, season: dict) -> None:
    """Pictures + voice → the finished film and its cover, which then wait for Paylaş."""
    n, ready, pictures = ep["n"], HERE / "episodes" / ep["id"], WORK / "pictures"
    api.status(f"{n}. bölümün resimleri çiziliyor…", busy=True)
    if ready.is_dir():                                      # pictures that were made by hand
        shutil.copytree(ready, pictures, ignore=shutil.ignore_patterns("*.mp3", "*.json"))
    else:
        draw_all(ep, season, pictures)
    api.status(f"{n}. bölümün videosu ve kapağı hazırlanıyor…", busy=True)
    cover = render_cover(ep, pictures)
    video = render(ep, pictures, WORK / "voice")
    seconds = check_video(video)
    api.call("PUT", "story/cover", cover.read_bytes(), "image/jpeg", id=ep["id"])
    save(ep, status="ready", asset=upload(ep, video), seconds=round(seconds))
    api.status(f"{n}. bölüm hazır. İzle, beğenirsen Paylaş'a bas.")


# ------------------------------------------------------------------ publish
def post_youtube(ep: dict) -> str | None:
    story = ep["episode"]
    with urllib.request.urlopen(urllib.request.Request(f"{api.worker_url()}/pub/v/{int(ep['asset'])}.mp4", headers={"User-Agent": "story-bot"}), timeout=300) as r:
        film = r.read()
    return youtube.upload(film, f"{story['hook']} | Karar Hattı {ep['n']}", caption(story, "Abone ol"), [*story["tags"], *TAGS])


def post_instagram(ep: dict) -> str | None:
    url = f"{api.worker_url()}/pub/v/{int(ep['asset'])}.mp4"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=0-99", "User-Agent": "story-bot"}), timeout=60) as r:
        r.read()                                            # Instagram must be able to open it
    made = api.call_json("POST", "social/ig-create", {"video_url": url, "caption": ep["caption"], "cover_url": f"{api.worker_url()}/pub/c/{ep['id']}.jpg"})
    if made.get("skipped"):
        return None
    if not made.get("id"):
        raise RuntimeError(f"Instagram videoyu almadı: {made}")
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


def comment_instagram(media: str, text: str) -> None:
    api.call("POST", "social/ig-comment", {"media_id": media, "message": text}, retry=False)


PLACES = (("Instagram", "media_id", post_instagram, comment_instagram), ("YouTube", "youtube_id", post_youtube, youtube.comment))


def publish(ep_id: str) -> None:
    """Posts where the episode is still missing. One place that fails doesn't stop the other."""
    ep = api.call_json("GET", "story/episode", id=ep_id)
    if ep["status"] not in ("ready", "published"):
        raise RuntimeError("Bu bölüm henüz hazır değil.")
    ids, done, notes = {key: ep[key] for _, key, *_ in PLACES if ep.get(key)}, [], []
    for name, key, post, comment in PLACES:
        if key in ids:
            continue
        try:
            new = post(ep)
        except Exception as e:
            print(name, repr(e))
            notes.append(f"{name} olmadı: {e}")
            continue
        if not new:                                         # not connected
            continue
        ids = {**ids, key: new}
        done.append(name)
        api.call("PUT", "story/published", ids, id=ep_id)   # all ids every time: the memory may still show the old list
        try:
            comment(new, first_comment(ep))
        except Exception as e:                              # the video is live, only the comment is missing
            print(name, "first comment:", repr(e))
            notes.append(f"{name} ilk yorumu yazılamadı, istersen kendin yaz.")
    if not done:
        raise RuntimeError(" ".join(notes) or "Paylaşılacak bağlı hesap yok ya da bölüm zaten paylaşılmış.")
    api.status(" ".join([f"{ep['n']}. bölüm yayında: {' ve '.join(done)}.", *notes, "Yorumlar gelince kararı buradan seç."]), error=any("olmadı" in n for n in notes))


def captions() -> None:
    for path in sorted((HERE / "episodes").glob("*.json")):
        try:
            saved = api.call_json("GET", "story/episode", id=path.stem)
        except api.ApiError as e:
            print(path.stem, e)                             # not made yet, or deleted in the panel
            continue
        meta = {k: v for k, v in saved.items() if k not in ("episode", "created")}
        ep = {**json.loads(path.read_text(encoding="utf-8")), "id": saved["id"], "n": saved["n"]}
        if saved["status"] == "published" or saved.get("caption") == caption(ep):
            continue
        api.call("PUT", "story/episode", {**meta, "caption": caption(ep), "episode": ep}, id=ep["id"])
        print(path.stem, "new description")


def main() -> None:
    try:
        mode, *rest = sys.argv[1:]
        {"make": make, "film": film_from_uploads, "publish": publish, "captions": captions}[mode](*rest)
    except Exception as e:
        text = str(e)
        if "daily free allocation" in text:
            text = "Bugünkü ücretsiz çizim ve yazı hakkı bitti. Gece 03:00'ten sonra tekrar dene."
        api.status(f"Olmadı: {text[:400]}", error=True)
        raise


if __name__ == "__main__":
    main()
