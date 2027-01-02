"""Ring Escape reel generator.

Usage:
    python make_reel.py            # make 1 video
    python make_reel.py --count 2  # make 2 videos (the daily job)
    python make_reel.py --seconds 8 --rings 300   # quick preview
"""
import argparse
import json
import math
import logging
import os
import random
import subprocess
import sys
import threading
import time
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import audio
import audio_mix
import broll_auto
import social_meta
import stories
import stats
import footage
import numpy as np
import selection
import yt_heat
import render
from sim import Scene, Window, build_offsets, countdown_beats, fit_countdown, plan_windows, simulate

# Top quality: crf 16 capped at 20 Mbps (Instagram's Reels limit is 25 Mbps / 300 MB,
# TikTok 4 GB, YouTube far more) - a 60 s reel is ~110-150 MB, within every limit.
MAX_BITRATE, BUFSIZE = "20M", "40M"
MAX_AHEAD_PER_WORKER = 6      # rendered-but-not-encoded frames per worker (6 MB each)

ROOT = Path(__file__).resolve().parent
log = logging.getLogger("reels_bot")


PREVIEW_SECONDS = 10
PREVIEW_CFG = {"frame_step": 2, "out_height": 854, "crf": 26}   # 480x854, 30 fps: small and quick


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text("utf-8"))


def make_one(cfg: dict, opts: argparse.Namespace) -> Path:
    out_dir = ROOT / cfg["output_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    history = ROOT / cfg["history_file"]

    pick, speed, samples = _pick_playable(cfg, opts)
    track = pick.track
    seconds = opts.seconds or pick.seconds or random.uniform(cfg["duration_min"], cfg["duration_max"])
    fps, outro = cfg["fps"], cfg["outro_seconds"]

    song_len = len(samples) / audio.SR
    wanted_start, heatmap = pick.start, []
    if cfg.get("youtube_heatmap", True):
        # YouTube's "most replayed" part beats our own cue / chorus guess
        heat_start, heatmap = yt_heat.replay(track.stem, song_len * speed, seconds * speed)
        if heat_start is not None and not pick.start_fixed:
            wanted_start = heat_start
    if wanted_start is None:
        start = audio.best_segment(samples, seconds)
    else:
        start = wanted_start / speed        # user time is in the original song
        if start >= song_len - 5:
            raise SystemExit(f"Başlangıç ({wanted_start:.0f}s) şarkının sonuna çok yakın ({song_len * speed:.0f}s).")
    if not pick.start_fixed:
        start = audio.loud_opening(samples, start, seconds)
    seconds = min(seconds, song_len - start)
    play_s = seconds - outro
    n_frames = int(play_s * fps) + int(outro * fps)
    seg = samples[int(start * audio.SR): int((start + seconds) * audio.SR)]
    feats = audio.analyse(seg, fps, n_frames)

    rnd = random.Random(random.randrange(1 << 30))
    beat_frames = np.round(np.asarray(feats.get("beats", []), float) * fps).astype(int)
    log.info("beats: %d (%.0f BPM)", len(beat_frames),
             60 * fps / float(np.median(np.diff(beat_frames))) if len(beat_frames) > 2 else 0)
    replay_open = yt_heat.open_curve(heatmap, start * speed, seconds, speed)
    ends = beat_frames[beat_frames > (play_s - 1.5) * fps]
    if len(ends):                                                  # the counter reaches 0 on a beat
        play_s = (min(int(ends[-1]), int(play_s * fps)) + 0.01) / fps
    chorus = audio.chorus_mask(seg, fps, int(play_s * fps), replay_open)
    windows = plan_windows(feats["env"], fps, play_s, rnd,
                           (cfg["break_rate_min"], cfg["break_rate_max"]), beat_frames,
                           replay=None if replay_open is None else replay_open[:int(play_s / yt_heat.BLOCK_S)],
                           chorus=chorus)
    countdown = countdown_beats(beat_frames, windows[-1], fps)
    windows = fit_countdown(windows, countdown)
    # an exact count from the user, else a round start number (1000, 1500, 2000 …) — reads
    # better on the cover and in the counter than 1554
    wanted = opts.rings or pick.rings or _round_rings(sum(w.rings for w in windows))
    windows = _scale_windows(windows, wanted)
    offsets = build_offsets(windows, rnd)
    mode, mode_gravity, ball_r = _game_mode(cfg, pick.mode)
    shape = opts.shape or pick.shape or stats.weighted_choice(list(cfg.get("ring_shapes", RING_SHAPES)), "shape")
    sides = RING_SHAPES.get(shape, 0)
    variant = opts.balls or pick.balls or stats.weighted_choice(list(cfg.get("ball_variants", BALL_VARIANTS)), "balls")
    n_balls, grow_px = BALL_VARIANTS.get(variant, (1, 0.0))
    if grow_px:
        ball_r = GROW_START_R                      # starts small, grows with every bounce
    log.info("game mode: %s, ball %dpx (%s), rings: %s", mode, ball_r, variant, shape)
    scene = Scene(
        rings=sum(w.rings for w in windows),
        inner_r=cfg["inner_radius_px"], spacing=cfg["ring_spacing_px"] * random.uniform(0.95, 1.15),
        ball_r=ball_r, ball_speed=cfg["ball_speed_px_s"],
        hw=random.uniform(0.20, 0.27), seed=rnd.randrange(1 << 30),
        offsets=tuple(offsets.tolist()), gravity=mode_gravity,
        sides=sides, shape_phase=(math.pi / 2 - math.pi / sides) if sides else 0.0,   # flat floor
        balls=n_balls, grow_px=grow_px,
    )
    log.info("escape windows: %s", ", ".join(f"{w.start / fps:.1f}-{w.end / fps:.1f}s:{w.rings}" for w in windows))
    theme = opts.theme or pick.theme or stats.weighted_choice(list(render.THEMES), "theme")
    log.info("track=%s speed=%.2f start=%.1fs (song time %.1fs) len=%.1fs rings=%d theme=%s",
             track.name, speed, start, start * speed, seconds, scene.rings, theme)

    states = simulate(scene, windows, fps, play_s, outro, countdown)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    base = out_dir / f"{stamp}_{theme}"
    mix_wav = base.with_suffix(".wav")
    _build_soundtrack(cfg, track, start, seconds, speed, states, int(play_s * fps), mix_wav, replay_open)
    video = base.with_suffix(".mp4")
    fx = {"bloom_strength": cfg["bloom_strength"] * random.uniform(0.75, 1.25),
          "bloom_radius": cfg["bloom_radius"] * random.uniform(0.8, 1.3),
          "fps": fps, "footage_strength": cfg.get("footage_strength", 0.9)}
    foot_file = base.with_suffix(".footage.npy")
    episode = _next_episode(history) if opts.remove_song or opts.preview else None   # daily series number
    fx["episode"] = episode
    hook = stats.weighted_choice(cfg.get("hook_overlays") or [""], "hook") if render.SHOW_HOOK else ""
    fx["hook"] = hook.replace("{rings}", str(scene.rings))
    fx["answer"] = _song_label(track.stem, speed)
    fx["requested"] = bool(pick.from_queue_line) or getattr(opts, "requested", False)   # the queue = viewers' requests
    fx["theme2"] = theme                                               # one colour from start to end
    fx["finale_start"] = windows[-1].start
    fx["trail"] = stats.weighted_choice(["comet", "rainbow", "fire", "glow"], "trail")
    fx["first_state"] = states[0]
    fx["loop_from"] = 0.3        # outro fraction: 0 bursts, then it melts straight into the first frame
    auto_dir = ROOT / "broll_auto"
    if opts.footage:                          # a picture inside the rings only when "Görüntü ekle" is ticked
        clips = footage.list_clips(ROOT / "broll")
        if cfg.get("auto_broll", True):
            energy = float(np.clip(np.mean(feats["env"]), 0, 1))
            clips += broll_auto.fetch(track.stem, energy, auto_dir, random.Random(scene.seed),
                                      cfg.get("auto_broll_clips", 8))
        look_colours = tuple(render.THEMES[theme][c] for c in ("fill", "trap", "neon"))
        fx["footage"] = footage.build(clips, seconds, cfg["width"], cfg["height"], random.randrange(1 << 30),
                                      foot_file, look_colours, _scene_cuts(beat_frames / fps, seconds))["path"]
    # cover / thumbnail: the finale breakout moment (also sent to Instagram + TikTok)
    fin = windows[-1]
    thumb_idx = _cover_frame(states, fin, fps)
    cover_ms = int(thumb_idx * 1000 / fps)
    out_cfg = {**cfg, **PREVIEW_CFG} if opts.preview else cfg
    shown = states[:PREVIEW_SECONDS * fps] if opts.preview else states
    try:
        _encode(out_cfg, scene, theme, feats, fx, shown, mix_wav, video, base.with_suffix(".jpg"), thumb_idx)
    finally:
        mix_wav.unlink(missing_ok=True)
        foot_file.unlink(missing_ok=True)
        for f in footage.list_clips(auto_dir):
            f.unlink(missing_ok=True)

    if opts.preview:              # nothing is used up: queue, song list and history stay as they are
        settings = {"song": track.name, "start": _clock(start * speed), "theme": theme, "rings": str(scene.rings),
                    "balls": variant, "shape": shape, "mode": mode, "seconds": str(round(seconds)), "speed": str(speed)}
        _share_preview(video, {"id": stamp, "part": episode, "settings": settings})
        return video

    if pick.from_queue_line:
        selection.consume_queue_line(ROOT / "queue.txt", pick.from_queue_line)
    story = _pick_story(history, shape, mode, speed, variant)
    _write_caption(cfg, base, track, speed, scene.rings, episode, cover_ms, shape, story, n_balls)
    if opts.remove_song and cfg.get("remove_used_songs", True) and os.environ.get("WORKER_URL"):
        import cloud_sync
        cloud_sync.remove_music(track.name)       # never pick this song again
        track.unlink(missing_ok=True)
    _append_history(history, {"time": stamp, "track": track.name, "video": video.name,
                              "theme": theme, "rings": scene.rings, "speed": speed,
                              "song_start_s": round(start * speed, 2), "hook": hook,
                              "mode": mode, "shape": shape, "balls": variant, "trail": fx.get("trail"), "theme2": fx.get("theme2"),
                              "episode": episode, "seconds": round(seconds, 1),
                              "story": story["id"]})
    return video


SCENE_MIN_S = 1.1              # a painted scene stays at least this long


def _scene_cuts(beats_s: np.ndarray, seconds: float) -> list[float]:
    """Times where the picture inside the rings changes: on a beat, about once a second."""
    cuts, last = [], 0.0
    for t in beats_s if len(beats_s) > 4 else np.arange(0, seconds, 1.5):
        if t - last >= SCENE_MIN_S:
            cuts.append(float(t))
            last = float(t)
    return cuts


def _song_label(stem: str, speed: float) -> str:
    """Song name for the screen: only characters the counter font can draw, else no answer line."""
    name = social_meta.clean_song(stem) + (" (Sped Up)" if speed != 1.0 else "")
    return name if all(ord(c) < 0x250 or c in "’‘“”–—" for c in name) else ""


MIN_SONG_S = 10.0             # anything shorter is a damaged upload, not a song


def _pick_playable(cfg: dict, opts: argparse.Namespace) -> tuple:
    """(pick, speed, samples) of the next song that can really be played. A damaged file is
    skipped for this run only: neither the song nor its queue line is removed."""
    damaged: frozenset = frozenset()
    while True:
        pick = selection.choose(cfg, ROOT, opts.song, opts.start, damaged)
        track = pick.track
        if track.stat().st_size == 0 and os.environ.get("WORKER_URL"):
            import cloud_sync
            cloud_sync.fetch_music(track)         # only the chosen song is downloaded
        speed = opts.speed if opts.speed is not None else pick.speed or _choose_speed(cfg, opts)
        try:
            samples = audio.decode(track, speed)
        except subprocess.CalledProcessError:
            samples = np.zeros(0, np.float32)
        if len(samples) >= MIN_SONG_S * audio.SR:
            return pick, speed, samples
        if opts.song:                             # this exact song was asked for
            raise SystemExit(f"Şarkı dosyası bozuk: {track.name}. Panelden yeniden yükle.")
        log.warning("damaged song skipped (upload it again in the panel): %s", track.name)
        damaged |= {track.name}


def _clock(seconds: float) -> str:
    """65.0 -> '1:05', 65.4 -> '1:05.4' (the queue's start format)."""
    tenths = round(seconds * 10)
    minutes, rest = divmod(tenths, 600)
    text = f"{minutes}:{rest // 10:02d}"
    return f"{text}.{rest % 10}" if rest % 10 else text


def _share_preview(video: Path, meta: dict) -> None:
    """Hand the preview and the exact settings it used to the panel."""
    log.info("preview: %s", meta)
    if os.environ.get("WORKER_URL"):
        import cloud_sync
        cloud_sync.push_preview(video, meta)


COVER_AFTER_BREAKOUT_S = 0.4   # flash + shake are over, shockwave and speed lines at full


def _cover_frame(states: list, fin, fps: int) -> int:
    """Most dramatic clean frame: just after the ball breaks out for the finale."""
    lo = max(0, fin.start - int(0.4 * fps))      # the escape can start a little early
    for i in range(lo, len(states)):
        st = states[i]
        if st.outro >= 0:
            break
        if st.open > 0.9 and st.shock_age >= COVER_AFTER_BREAKOUT_S:
            return i
    return fin.start + (fin.end - fin.start) // 3


ROUND_RINGS = tuple(range(300, 1000, 100)) + (1000, 1500, 2000)


def _round_rings(natural: int) -> int:
    """The round start number closest to what the music's escape windows would break."""
    return min(ROUND_RINGS, key=lambda r: abs(r - natural))


def _scale_windows(windows: list, total: int) -> list:
    have = sum(w.rings for w in windows)
    scaled = [Window(w.start, w.end, max(5, round(w.rings * total / have))) for w in windows]
    fix = total - sum(w.rings for w in scaled)
    last = scaled[-1]
    return scaled[:-1] + [Window(last.start, last.end, max(5, last.rings + fix))]


BALL_VARIANTS = {"single": (1, 0.0), "two-balls": (2, 0.0), "growing": (1, 0.55)}  # (balls, px/bounce)
GROW_START_R = 7

RING_SHAPES = {"circle": 0, "square": 4, "pentagon": 5, "hexagon": 6, "octagon": 8}   # name: sides

GAME_MODES = {                      # name: (gravity x, gravity y)  px/s²
    "classic": (0.0, 1500.0),
    "heavy": (0.0, 2300.0),
    "anti-gravity": (0.0, -1500.0),
    "sideways": (1500.0, 0.0),
    "zero-g": (0.0, 0.0),
}


def _game_mode(cfg: dict, forced: str | None = None) -> tuple[str, tuple, int]:
    weights = cfg.get("game_mode_weights", {"classic": 4, "heavy": 2, "anti-gravity": 1, "sideways": 1, "zero-g": 2})
    # weights become repeats in the list; stats skips the modes of the last videos
    pool = [n for n in weights if n in GAME_MODES for _ in range(int(weights[n]))]
    mode = forced if forced in GAME_MODES else stats.weighted_choice(pool, "mode")
    gx, gy = GAME_MODES[mode]
    if mode == "sideways" and random.random() < 0.5:
        gx = -gx
    return mode, (gx, gy), cfg.get("ball_radius_px", 16)


def _choose_speed(cfg: dict, opts: argparse.Namespace) -> float:
    if opts.speed is not None:
        return opts.speed
    return cfg["speedup_factor"] if random.random() < cfg["speedup_probability"] else 1.0


EDGE_FADE_S = 0.01            # only against clicks: the clip starts at full volume


def _build_soundtrack(cfg: dict, track: Path, start: float, seconds: float, speed: float,
                      states: list, outro_from: int, out: Path,
                      replay_open: np.ndarray | None = None) -> None:
    """Muffled while the ball is trapped, loud and bright when rings break,
    and the whole mix swells up in the song's viral part (chorus / drop)."""
    fps = cfg["fps"]
    lead = cfg["outro_seconds"] if start >= cfg["outro_seconds"] else 0.0      # music before the clip, for the loop
    music = audio_mix.load_segment(track, start - lead, seconds + lead, speed, audio.speed_filter)
    cut = int(lead * audio_mix.MIX_SR)
    music = audio_mix.loop_tail(music[cut:], music[:cut])
    hype = audio_mix.hype_curve(music)
    log.info("viral part: %.0f%% of the clip", 100 * float((hype > 0.5).mean()))
    if cfg.get("chorus_muffle", False):
        # clear in the most replayed part (YouTube), else in the loud chorus; muffled elsewhere
        has_replay = replay_open is not None and replay_open.max() > 0.5
        mix = audio_mix.apply_chorus_mix(music, replay_open if has_replay else hype, cfg)
        log.info("clear part (%s): %.0f%% of the clip", "most replayed" if has_replay else "chorus",
                 100 * float(((replay_open if has_replay else hype) > 0.5).mean()))
    elif cfg["reactive_audio"]:
        curve = np.array([s.open for s in states], np.float32)
        mix = audio_mix.apply_reactive_mix(music, curve, fps, cfg)
        log.info("reactive audio: open %.0f%% of the time", 100 * float((curve[:outro_from] > 0.5).mean()))
    else:
        mix = music
    mix = audio_mix.apply_hype_gain(mix, hype, cfg.get("verse_gain_db", -4.0))
    if cfg.get("impact_sounds", False):
        root = random.choice([392.0, 440.0, 493.9, 523.3, 587.3])   # G4..D5
        mix = audio_mix.add_impact_sounds(mix, states, fps, cfg.get("impact_gain_db", -20.0), root)
    fade_out = EDGE_FADE_S if lead else cfg["outro_seconds"] * 0.8
    mix = audio_mix.finish(mix, EDGE_FADE_S, fade_out, cfg["loudness_db"])
    audio_mix.write_wav(mix, out)


def _encode(cfg: dict, scene: Scene, theme: str, feats: dict, fx: dict, states: list,
            audio_file: Path, video: Path, thumb: Path, thumb_idx: int) -> None:
    w, h, fps = cfg["width"], cfg["height"], cfg["fps"]
    step = cfg.get("frame_step", 1)                              # previews draw every 2nd frame
    size = f"scale=-2:{cfg['out_height']}:flags=lanczos:" if cfg.get("out_height") else "scale="
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps // step), "-i", "-", "-i", str(audio_file),
           # BT.709 conversion + tags: without them platforms guess BT.601 and colours look washed out
           "-vf", f"{size}out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                  "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
           "-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-level:v", "5.1",
           "-crf", str(cfg["crf"]), "-maxrate", MAX_BITRATE, "-bufsize", BUFSIZE,
           "-g", str(fps // 2), "-bf", "2",                      # keyframe every 0.5 s (platform spec)
           "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(video)]
    cpus = os.cpu_count() or 2
    # small machines (CI runners) use every core; big desktops keep 2 free and cap RAM use
    workers = (int(os.environ.get("REELS_WORKERS", 0)) or cfg["workers"]
               or max(1, min(8, cpus - 2 if cpus > 8 else cpus)))
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        _render_into(ff, cfg, scene, theme, feats, fx, states, thumb, thumb_idx, workers)
    except BaseException:
        ff.kill()                     # free the .wav so the caller can clean up; real error stays visible
        ff.wait()
        raise


def _render_into(ff: subprocess.Popen, cfg: dict, scene: Scene, theme: str, feats: dict, fx: dict,
                 states: list, thumb: Path, thumb_idx: int, workers: int) -> None:
    w, h, fps = cfg["width"], cfg["height"], cfg["fps"]
    t0, step = time.time(), cfg.get("frame_step", 1)
    thumb_idx = min(max(0, thumb_idx), len(states) - 1)
    # backpressure: imap would render ahead without limit while ffmpeg is the slower side,
    # piling up 6 MB frames until RAM runs out on long videos — cap the frames in flight
    in_flight = threading.BoundedSemaphore(workers * MAX_AHEAD_PER_WORKER)

    def jobs():
        for idx in range(0, len(states), step):
            in_flight.acquire()
            yield idx, states[idx]

    with Pool(workers, initializer=render.init_worker,
              initargs=(w, h, scene, theme, feats, fx)) as pool:
        for n, frame in enumerate(pool.imap(render.render_frame, jobs(), chunksize=2)):
            i = n * step
            in_flight.release()
            try:
                ff.stdin.write(frame)
            except BrokenPipeError as exc:
                raise RuntimeError(f"ffmpeg stopped early at frame {i}") from exc
            if i <= thumb_idx < i + step:
                render.save_thumbnail(frame, w, h, thumb)
            if i % (fps * 5) == 0:
                log.info("frame %d/%d (%.0fs)", i, len(states), time.time() - t0)
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg encode failed")
    log.info("done in %.0fs", time.time() - t0)


def _write_caption(cfg: dict, base: Path, track: Path, speed: float, rings: int,
                   episode: int | None, cover_ms: int | None = None, shape: str = "circle",
                   story: dict | None = None, balls: int = 1) -> None:
    """Plain caption (.txt, phone panel) + per-platform titles/captions (.social.json)."""
    hook = random.choice(cfg["hooks"])
    genre = broll_auto.genre_tags(track.stem)
    meta = social_meta.build(hook, track.stem, speed, rings, genre, random.Random(), episode, shape, story, balls)
    # the panel's caption (manual TikTok uploads) = the same short caption the bot posts
    base.with_suffix(".txt").write_text(meta["tiktok"]["caption"] + "\n", "utf-8")
    if cover_ms is not None:
        meta["cover_ms"] = cover_ms
    social_meta.write(base.with_suffix(".social.json"), meta)


def _pick_story(history: Path, shape: str, mode: str, speed: float, variant: str = "single") -> dict:
    """Long caption read that fits this video; no story repeats until all were used."""
    items = json.loads(history.read_text("utf-8")) if history.exists() else []
    recent = stories.used_this_round([h.get("story") for h in items if h.get("story")])
    fits = [shape, mode, variant, "music"] + (["speed"] if speed != 1.0 else [])
    return stories.pick(random.Random(), fits, recent)


def _next_episode(history: Path) -> int:
    """Series number ("Part N"): the last numbered video + 1. Numbering started with
    Part 1 on 2026-12-06; older and test videos are not counted, since every
    platform has a different number of them."""
    items = json.loads(history.read_text("utf-8")) if history.exists() else []
    return 1 + max([int(h.get("episode") or 0) for h in items] + [0])


def _append_history(path: Path, entry: dict) -> None:
    items = json.loads(path.read_text("utf-8")) if path.exists() else []
    path.write_text(json.dumps(items + [entry], ensure_ascii=False, indent=1), "utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Ring Escape reel generator")
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--seconds", type=float, help="override duration")
    ap.add_argument("--rings", type=int, help="override ring count")
    ap.add_argument("--theme", choices=list(render.THEMES))
    ap.add_argument("--balls", choices=list(BALL_VARIANTS), help="tek top / iki top / büyüyen top")
    ap.add_argument("--shape", choices=list(RING_SHAPES), help="halka şekli (yoksa rastgele)")
    ap.add_argument("--song", help="şarkı adı (parçası yeter) veya dosya yolu")
    ap.add_argument("--start", help="şarkının başlangıç noktası, ör. 1:05 veya 65")
    ap.add_argument("--speed", type=float, help="1.0 = normal, 1.18 = sped up")
    ap.add_argument("--footage", action="store_true",
                    help="halkalarda arka plan görüntüsü (B-roll) göster; varsayılan kapalı")
    ap.add_argument("--remove-song", action="store_true",
                    help="kullanılan şarkıyı listeden sil (sadece günlük otomatik üretim)")
    ap.add_argument("--preview", action="store_true",
                    help="sıradaki videonun ilk 10 saniyesi, küçük boy; kuyruk / liste / geçmiş değişmez")
    args = ap.parse_args()
    if args.preview and (args.remove_song or args.count != 1):
        ap.error("--preview tek başına kullanılır")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(ROOT / "bot.log", encoding="utf-8")])
    cfg = load_config()
    for n in range(args.count):
        try:
            log.info("video %d/%d -> %s", n + 1, args.count, make_one(cfg, args))
        except Exception:
            log.exception("video %d failed", n + 1)
            raise


if __name__ == "__main__":
    main()
