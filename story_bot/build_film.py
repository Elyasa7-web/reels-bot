"""Builds the film of one episode: timeline + sound mix + HyperFrames page.

build(episode, voice_dir, sfx_dir, project_dir) writes project/index.html and project/assets/mix.wav.
voice_dir comes from narrate.py, the pictures are project/assets/v/<scene>.jpg.
"""
import html
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from turkish import lower, upper

SR = 48000
GAP, GAP_CALLER, GAP_CARD, TAIL = 0.22, 0.55, 0.5, 2.6
INDOOR_RAIN = 0.35
W, H = 1080, 1920
SERIES = "KARAR HATTI"
OPENING, LIKE = 2.5, 2.6         # seconds the vote result / the like request stay on screen
HEARTBEAT = (0.5, 0.85)          # part of the story with a heartbeat


# ------------------------------------------------------------------ timeline
def decode(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def build_timeline(ep: dict, voice: Path) -> tuple[list, float]:
    """Places every line after the previous one; returns lines with absolute word times."""
    segs = json.loads((voice / "voice.json").read_text(encoding="utf-8"))
    audio = {f: decode(voice / f) for f in {s["file"] for s in segs}}
    lines, t = [], 0.15
    for i, (ln, seg) in enumerate(zip(ep["lines"], segs, strict=True)):
        tokens, a0 = ln["text"].split(), seg["from"]
        if len(tokens) != len(seg["words"]):
            raise ValueError(f"line {i}: {len(tokens)} words in the text, {len(seg['words'])} in the voice")
        clip = audio[seg["file"]][int(a0 * SR):int(seg["to"] * SR)]
        if i and ln.get("card"):
            t += GAP_CARD
        dur = len(clip) / SR
        lines.append({**ln, "i": i, "start": t, "end": t + dur, "clip": clip,
                      "words": [(tok, t + a - a0, t + b - a0) for tok, (a, b) in zip(tokens, seg["words"])]})
        nxt = ep["lines"][i + 1] if i + 1 < len(ep["lines"]) else None
        t += dur + (GAP_CALLER if ln["who"] != "n" or (nxt and nxt["who"] != "n") else GAP)
    return lines, t + TAIL


def build_shots(lines: list, total: float) -> list:
    """One shot per scene; a long line gets a second framing at its sentence break."""
    shots = []
    for ln in lines:
        start = max(0.0, ln["start"] - 0.12)
        if shots and shots[-1]["scene"] == ln["scene"]:
            continue
        shots.append({"scene": ln["scene"], "start": start, "zoom": 0})
        breaks = [ln["words"][k + 1][1] for k, w in enumerate(ln["words"][:-1]) if w[0][-1] in ".!?"]
        last = start
        for b in breaks:
            if b - last > 2.6 and ln["end"] - b > 1.2:
                shots.append({"scene": ln["scene"], "start": b - 0.06, "zoom": shots[-1]["zoom"] + 1})
                last = b
    for a, b in zip(shots, shots[1:] + [{"start": total}]):
        a["end"] = b["start"]
    return shots


def caption_groups(lines: list) -> list:
    out = []
    for ln in lines:
        cur = []
        spoken = ln["words"]
        if ln.get("card"):      # the card already shows the first sentence
            spoken = spoken[next((k for k, w in enumerate(spoken) if w[0][-1] in ".!?"), -1) + 1:]
        for k, w in enumerate(spoken):
            cur.append(w)
            text = " ".join(x[0] for x in cur)
            nxt = spoken[k + 1][0] if k + 1 < len(spoken) else ""
            if not nxt or w[0][-1] in ".!?," or len(cur) == 4 or len(text) + len(nxt) > 21:
                out.append({"who": ln["who"], "words": cur, "start": cur[0][1] - 0.04})
                cur = []
    for a, b in zip(out, out[1:]):
        a["end"] = min(b["start"], a["words"][-1][2] + 0.45)
    out[-1]["end"] = out[-1]["words"][-1][2] + 0.45
    return out


# ------------------------------------------------------------------ sound
def band(x: np.ndarray, lo: float | None, hi: float | None, order: int = 2) -> np.ndarray:
    if lo and hi:
        sos = butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    else:
        sos = butter(order, lo or hi, "highpass" if lo else "lowpass", fs=SR, output="sos")
    return sosfilt(sos, x).astype(np.float32)


def phone_voice(x: np.ndarray, rnd: np.random.Generator) -> np.ndarray:
    y = np.tanh(band(x, 350, 3300, 4) * 3.2) * 0.5
    y = y / (np.abs(y).max() + 1e-6) * 0.62
    return y + band(rnd.standard_normal(len(x)).astype(np.float32), 600, 3000) * 0.012


def ring(rnd: np.random.Generator) -> np.ndarray:
    """One old-telephone ring: two bells struck 22 times a second."""
    t = np.arange(int(0.9 * SR)) / SR
    strike = np.exp(-((t * 22) % 1) * 2.2)
    tone = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((1210, .5), (1520, .45), (2710, .22), (3390, .15)))
    return (tone * strike * np.clip((0.9 - t) * 9, 0, 1) * np.clip(t * 80, 0, 1)).astype(np.float32)


def drone(n: int, rnd: np.random.Generator) -> np.ndarray:
    """Low uneasy bed in D; gets brighter and louder towards the choice."""
    t = np.arange(n) / SR
    rise = np.clip(t / t[-1], 0, 1) ** 1.4
    chords = [(73.42, 110.0, 174.61), (69.30, 110.0, 164.81), (65.41, 98.0, 155.56), (73.42, 103.83, 174.61)]
    out = np.zeros(n, np.float32)
    span = 9.0
    for k in range(int(t[-1] / span) + 2):
        c, w = k * span, span * 0.75
        a, b = max(0, int((c - w) * SR)), min(n, int((c + w) * SR))
        if a >= b:
            continue
        tt = t[a:b]
        env = np.cos((tt - c) / w * np.pi / 2) ** 2
        for f in chords[k % len(chords)]:
            for det in (-0.35, 0.0, 0.41):
                ph = 2 * np.pi * (f + det) * tt + rnd.uniform(0, 6.28)
                out[a:b] += (env * (np.sin(ph) + 0.45 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)) * 0.05).astype(np.float32)
    return out * (0.6 + 0.7 * rise).astype(np.float32)


def heartbeat(n: int, start: float, end: float) -> np.ndarray:
    out, t = np.zeros(n, np.float32), start
    while t < end:
        for off, g in ((0, 1.0), (0.24, 0.65)):
            a = int((t + off) * SR)
            tt = np.arange(int(0.22 * SR)) / SR
            hit = g * np.sin(2 * np.pi * (62 * tt - 60 * tt ** 2)) * np.exp(-tt * 20) + 0.25 * g * np.sin(2 * np.pi * 140 * tt) * np.exp(-tt * 38)
            m = min(len(hit), n - a)
            if m > 0:
                out[a:a + m] += hit[:m].astype(np.float32)
        t += 0.92 - 0.2 * (t - start) / max(1, end - start)
    return out


def mix(ep: dict, lines: list, shots: list, total: float, sfx: Path, dst: Path) -> None:
    n, rnd = int(total * SR), np.random.default_rng(7)
    voice, fx = np.zeros(n, np.float32), np.zeros(n, np.float32)

    def put(buf, x, at, gain=1.0):
        a = max(0, int(at * SR))
        m = min(len(x), n - a)
        if m > 0:
            buf[a:a + m] += x[:m] * gain

    for ln in lines:
        x = ln["clip"]
        x = phone_voice(x, rnd) if ln["who"] != "n" else band(x, 70, None) / (np.abs(x).max() + 1e-6) * 0.72
        fade = int(0.02 * SR)
        x[:fade] *= np.linspace(0, 1, fade)
        x[-fade:] *= np.linspace(1, 0, fade)
        put(voice, x, ln["start"])
    vote = lines[-1]["start"]
    s = {p.stem: decode(p) for p in sfx.glob("*.wav")}
    cuts = [x for x in shots[1:] if x["zoom"] == 0]
    for k, c in enumerate(cuts):
        name = ("swish", "velvet", "tight")[k % 3]
        put(fx, s[name], c["start"] - int(np.argmax(np.abs(s[name]))) / SR, 0.16)
    for ln in lines:
        if ln.get("card"):
            put(fx, s["hit"], ln["start"] - 0.2, 0.5)
    heard = set()
    for x in shots:                                   # every scene makes its sound once
        sound = ep["scenes"][x["scene"]].get("sound")
        if not sound or x["scene"] in heard:
            continue
        heard.add(x["scene"])
        if sound == "telefon":
            for k in range(2):
                put(fx, ring(rnd), x["start"] + 1.2 + k * 2.7, 0.05)
        else:
            name, gain = {"tik": ("toggle", 0.5), "klavye": ("typing", 0.4), "vurus": ("deep", 0.4)}[sound]
            put(fx, s[name], x["start"] + 0.05, gain)
    put(fx, s["riser"], vote - len(s["riser"]) / SR, 0.22)
    level = np.full(n, INDOOR_RAIN, np.float32)
    for x in shots:
        level[int(x["start"] * SR):int(x["end"] * SR)] = 1.0 if ep["scenes"][x["scene"]].get("rain") else INDOOR_RAIN
    k = int(0.25 * SR)
    level = np.convolve(np.pad(level, (k // 2, k - k // 2 - 1), "edge"), np.ones(k, np.float32) / k, "valid")[:n] if k < n else level
    noise = rnd.standard_normal(n).astype(np.float32)
    rain = (band(noise, 900, 7000) * 0.035 + band(noise, 180, 900) * 0.03) * level
    duck = 1 - 0.45 * np.clip(band(np.abs(voice), None, 4) * 9, 0, 1)
    out = voice + fx + (drone(n, rnd) * 0.36 + rain) * duck + heartbeat(n, vote * HEARTBEAT[0], vote * HEARTBEAT[1]) * 0.28
    out[-int(1.2 * SR):] *= np.linspace(1, 0, int(1.2 * SR)) ** 1.5
    raw = dst.with_suffix(".raw.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", str(raw)], input=(out * 0.7).tobytes(), check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", "loudnorm=I=-14.5:TP=-1.5:LRA=9", "-ar", str(SR), "-ac", "2", str(dst)], check=True)
    raw.unlink()


# ------------------------------------------------------------------ page
def quiet_line(lines: list) -> dict | None:
    """A long enough line around the middle without card, numbers or caller: room for the like request."""
    end = lines[-1]["start"]
    free = [ln for k, ln in enumerate(lines[:-1]) if k and ln["who"] == "n" and not ln.get("card") and not ln.get("stats")
            and 0.35 * end < ln["start"] < 0.75 * end and ln["end"] - ln["start"] > LIKE - 0.8
            and not any(x.get("card") for x in lines[k + 1:k + 2])]
    return min(free, key=lambda ln: abs(ln["start"] - 0.55 * end), default=None)


def engagement(ep: dict, lines: list, total: float) -> tuple[list, list]:
    """Vote result at the start, like request in the middle, follow button at the end."""
    body, js, result = [], [], ep.get("result")
    if result:
        # a percentage only when the audience really chose this
        if result["byAudience"] and result["percent"] is not None:
            head, bar = f'SEYİRCİ SEÇTİ: {result["winner"]}', f'<div class="bar"><i id="resbar" style="width:{result["percent"]}%"></i><b>%{result["percent"]}</b></div>'
            js.append(f'tl.fromTo("#resbar",{{scaleX:0}},{{scaleX:1,duration:0.7,ease:"power3.out"}},0.15);')
        else:
            head, bar = f'KARAR: {result["winner"]}', ""
        body.append(f'<div id="res" class="clip res" data-start="0" data-duration="{OPENING}" data-track-index="7"><div id="resin"><b>{html.escape(head)}</b>{bar}</div></div>')
        js.append(f'tl.to("#resin",{{opacity:0,y:-30,duration:0.2,ease:"power2.in"}},{OPENING - 0.22});')
    quiet = quiet_line(lines)
    if quiet and ep.get("like"):
        t = quiet["start"]
        body.append(f'<div id="like" class="clip like" data-start="{t:.3f}" data-duration="{LIKE}" data-track-index="7"><div id="likein"><svg id="heart" viewBox="0 0 24 24"><path d="M12 21s-8.5-5.4-10.3-10.2C.3 7 2.600 3.500 6.200 3.500c2.400 0 4.400 1.300 5.800 3.500 1.400-2.200 3.400-3.500 5.800-3.500 3.600 0 5.900 3.500 4.500 7.300C20.500 15.600 12 21 12 21z"/></svg>{html.escape(ep["like"])}</div></div>')
        js += [f'tl.fromTo("#likein",{{opacity:0,y:30}},{{opacity:1,y:0,duration:0.25,ease:"power3.out"}},{t:.3f});',
               f'tl.fromTo("#heart",{{scale:0.5}},{{scale:1,duration:0.4,ease:"back.out(4)"}},{t + .2:.3f});',
               f'tl.to("#heart",{{scale:1.25,duration:0.18,yoyo:true,repeat:3,ease:"sine.inOut"}},{t + .9:.3f});',
               f'tl.to("#likein",{{opacity:0,duration:0.2}},{t + LIKE - .22:.3f});']
    vote = lines[-1]
    at = next((w[1] for w in vote["words"] if lower(w[0]).startswith("takip")), vote["end"])
    body.append(f'<div id="follow" class="clip follow" data-start="{at - .05:.3f}" data-duration="{total - at + .05:.3f}" data-track-index="7"><div id="followin"><b>+ TAKİP ET</b>{ep["n"] + 1}. BÖLÜM BURADA</div></div>')
    js.append(f'tl.fromTo("#followin",{{opacity:0,scale:0.85}},{{opacity:1,scale:1,duration:0.25,ease:"back.out(2)"}},{at - .05:.3f});')
    return body, js


def page(ep: dict, lines: list, shots: list, total: float) -> str:
    vote = lines[-1]
    first_call = next((k for k, ln in enumerate(lines) if ln["who"] != "n"), None)
    call = lines[max(0, first_call - 1)]["start"] if first_call is not None else total    # the line before it answers the phone
    body, js = engagement(ep, lines, total)
    moves = [(1.04, 1.13, 0, 0), (1.22, 1.14, 2, -1), (1.06, 1.15, -1.5, 1), (1.26, 1.36, 0, 2)]
    for k, s in enumerate(shots):
        z0, z1, dx, dy = moves[(k if s["zoom"] == 0 else k + 1) % 4] if s["zoom"] == 0 else (1.26 + .14 * (s["zoom"] - 1), 1.34 + .14 * (s["zoom"] - 1), 0, 1)
        d = s["end"] - s["start"]
        body.append(f'<div id="s{k}" class="clip shot" data-start="{s["start"]:.3f}" data-duration="{d:.3f}" data-track-index="1">'
                    f'<div class="cam" id="c{k}"><img id="i{k}" src="assets/v/{s["scene"]}.jpg" /></div></div>')
        js.append(f'tl.fromTo("#c{k}",{{scale:{z0},xPercent:{-dx},yPercent:{-dy}}},{{scale:{z1},xPercent:{dx},yPercent:{dy},duration:{d:.3f},ease:"none"}},{s["start"]:.3f});')
        if s["zoom"] == 0 and k:
            js.append(f'tl.fromTo("#i{k}",{{filter:"brightness(1.9) contrast(1.1)"}},{{filter:"brightness(1) contrast(1)",duration:0.22,ease:"power2.out"}},{s["start"]:.3f});')
    for k, g in enumerate(caption_groups(lines)):
        spans = " ".join(f'<span id="w{k}_{m}">{html.escape(upper(x[0]).rstrip(".,"))}</span>' for m, x in enumerate(g["words"]))
        body.append(f'<div id="g{k}" class="clip cap {"n" if g["who"] == "n" else "g"}" data-start="{g["start"]:.3f}" data-duration="{g["end"] - g["start"]:.3f}" data-track-index="3"><div>{spans}</div></div>')
        for m, x in enumerate(g["words"]):
            js.append(f'tl.fromTo("#w{k}_{m}",{{opacity:0.28}},{{opacity:1,duration:0.07}},{max(g["start"], x[1] - 0.03):.3f});')
    for ln in lines:
        if ln.get("card"):
            i = ln["i"]
            body.append(f'<div id="k{i}" class="clip card" data-start="{ln["start"] - 0.2:.3f}" data-duration="1.75" data-track-index="4"><div id="kk{i}">{html.escape(ln["card"])}</div></div>')
            js.append(f'tl.fromTo("#kk{i}",{{scale:1.5,opacity:0}},{{scale:1,opacity:1,duration:0.16,ease:"power4.out"}},{ln["start"] - 0.2:.3f});')
            js.append(f'tl.to("#kk{i}",{{opacity:0,duration:0.14}},{ln["start"] + 1.36:.3f});')
        if ln.get("stats"):      # big numbers of a line, shown when they are spoken
            i, at = ln["i"], [x[1] for x in ln["words"] if x[0][0].isdigit()]
            cells = "".join(f'<div id="n{i}_{k}"><b>{html.escape(x["value"])}</b> {html.escape(x["unit"])}<i>{html.escape(x["label"])}</i></div>' for k, x in enumerate(ln["stats"]))
            body.append(f'<div id="e{i}" class="clip eta" data-start="{at[0] - .1:.3f}" data-duration="{ln["end"] + .15 - at[0]:.3f}" data-track-index="5">{cells}</div>')
            js += [f'tl.fromTo("#n{i}_{k}",{{opacity:0,y:24}},{{opacity:1,y:0,duration:0.2,ease:"power3.out"}},{a - .05:.3f});' for k, a in enumerate(at[:len(ln["stats"])])]
    # voting buttons
    say = {lower(x[0].strip(".,")): x[1] for x in vote["words"]}
    a, b = ep["choices"]
    body.append(f'<div id="vote" class="clip vote" data-start="{vote["start"]:.3f}" data-duration="{total - vote["start"]:.3f}" data-track-index="6"><p id="vq">YORUMLARA TEK KELİME YAZ</p><div><b id="va">{a}</b><em>ya da</em><b id="vb">{b}</b></div></div>')
    js += [f'tl.fromTo("#vq",{{opacity:0}},{{opacity:1,duration:0.2}},{vote["start"]:.3f});']
    js += [f'tl.fromTo("#{i}",{{opacity:0.15,scale:0.9}},{{opacity:1,scale:1,duration:0.22,ease:"back.out(2.5)"}},{x - .05:.3f});' for i, x in (("va", say[lower(a)]), ("vb", say[lower(b)]))]
    caller = [[round(l["start"], 2), round(l["end"], 2)] for l in lines if l["who"] != "n"]
    wet = [[round(s["start"], 2), round(s["end"], 2)] for s in shots if ep["scenes"][s["scene"]].get("rain")]
    return PAGE.format(w=W, h=H, total=f"{total:.3f}", body="\n".join(body), js="\n".join(js), series=SERIES, ep=ep["n"], idle=ep["clock"],
                       caller=json.dumps(caller), wet=json.dumps(wet), call=f"{call:.2f}", vote=f'{vote["start"]:.2f}')


PAGE = """<!doctype html>
<html lang="tr"><head><meta charset="UTF-8" /><meta name="viewport" content="width={w}, height={h}" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{w}px;height:{h}px;overflow:hidden;background:#05080d}}
#root{{position:absolute;inset:0;overflow:hidden;font-family:"Montserrat",sans-serif;color:#f4efe4}}
.shot{{position:absolute;inset:0;overflow:hidden;z-index:1}}.cam{{position:absolute;inset:0}}.cam img{{width:100%;height:100%;object-fit:cover;display:block}}
#rain{{position:absolute;inset:0;z-index:2}}
#shade{{position:absolute;inset:0;z-index:3;background:radial-gradient(ellipse at center,rgba(0,0,0,0) 48%,rgba(3,6,12,.62) 100%),linear-gradient(to top,rgba(3,6,12,.72),rgba(3,6,12,0) 42%)}}
.cap{{position:absolute;left:0;right:0;z-index:6;text-align:center;font-weight:900;line-height:1.12;letter-spacing:-.01em;text-shadow:0 4px 0 rgba(0,0,0,.65),0 0 26px rgba(0,0,0,.9)}}
.cap.g{{color:#ffc65c;font-style:italic}}
.hud{{position:absolute;z-index:6;display:flex;justify-content:space-between;align-items:center;font-weight:700;letter-spacing:.06em;text-shadow:0 2px 10px #000}}
.hud b{{font-weight:900}}.hud b i{{font-style:normal;background:#f2a33a;color:#0a0f16;padding:4px 12px;margin-left:14px;border-radius:4px;text-shadow:none}}
#clock{{font-family:"JetBrains Mono",monospace}}
.card{{position:absolute;left:0;right:0;z-index:7;text-align:center;font-weight:900}}.card div{{display:inline-block;background:#f2a33a;color:#0a0f16;padding:14px 36px;border-radius:6px}}
.eta{{position:absolute;left:0;right:0;z-index:6;display:flex;justify-content:center}}.eta div{{background:rgba(5,10,18,.86);border-radius:10px;font-weight:700;text-align:center}}.eta b{{font-weight:900;line-height:1}}.eta i{{display:block;font-style:normal;font-size:.75em;color:#f2a33a;letter-spacing:.12em}}
.vote{{position:absolute;left:0;right:0;z-index:7;text-align:center}}.vote p{{font-weight:900;margin-bottom:26px;text-shadow:0 3px 12px #000}}.vote div{{display:flex;justify-content:center;align-items:center;gap:30px}}
.vote b{{font-weight:900;border-radius:14px;line-height:1.1}}#va{{background:#8fe0da;color:#06131a}}#vb{{background:#f2a33a;color:#150c02}}.vote em{{font-style:normal;font-weight:700;text-shadow:0 2px 10px #000}}
#wave{{position:absolute;left:50%;margin-left:-260px;width:520px;height:110px;z-index:5}}
.cap{{bottom:470px;font-size:76px;padding:0 90px}}.hud{{top:230px;left:70px;right:70px;font-size:30px}}.card{{top:470px;font-size:74px}}
.eta{{top:430px;gap:44px}}.eta div{{font-size:40px;padding:22px 40px}}.eta b{{font-size:110px}}.vote{{top:400px}}.vote p{{font-size:46px}}.vote b{{font-size:104px;padding:16px 56px}}.vote em{{font-size:40px}}
#wave{{bottom:700px}}
.res,.like,.follow{{position:absolute;left:0;right:0;z-index:8;display:flex;justify-content:center;font-weight:700}}
.res{{top:360px}}.res>div{{width:820px;background:rgba(5,10,18,.9);border-radius:14px;padding:30px 40px}}.res b{{font-weight:900;font-size:56px;line-height:1.15}}
.bar{{position:relative;height:66px;margin-top:20px;background:#223047;border-radius:8px;overflow:hidden}}.bar i{{position:absolute;inset:0 auto 0 0;background:#f2a33a;transform-origin:left}}.bar b{{position:absolute;left:20px;top:0;font-size:46px;line-height:66px;color:#fff;text-shadow:0 2px 6px rgba(0,0,0,.7)}}
.like{{top:340px}}.like>div{{display:flex;align-items:center;gap:22px;font-size:44px;background:rgba(5,10,18,.82);border-radius:60px;padding:18px 40px 18px 30px}}#heart{{width:66px;height:66px;fill:#ff4d5e}}
.follow{{top:760px}}.follow>div{{display:flex;align-items:center;gap:26px;font-size:38px;background:rgba(5,10,18,.86);border-radius:14px;padding:16px 34px 16px 16px}}.follow b{{font-weight:900;background:#f4efe4;color:#0a0f16;border-radius:8px;padding:10px 24px}}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total}" data-width="{w}" data-height="{h}">
{body}
<canvas id="rain" width="{w}" height="{h}"></canvas><div id="shade"></div>
<canvas id="wave" width="520" height="110"></canvas>
<div class="hud"><b>{series}<i>{ep}. BÖLÜM</i></b><span id="clock">{idle}</span></div>
<audio id="mix" src="assets/mix.wav" data-start="0" data-duration="{total}" data-track-index="9"></audio>
</div>
<script>
const tl = gsap.timeline({{paused:true}});
{js}
const CALLER={caller}, WET={wet}, CALL={call}, VOTE={vote}, W={w}, H={h}, IDLE="{idle}";
const rain=document.getElementById("rain").getContext("2d"), wave=document.getElementById("wave").getContext("2d"), clock=document.getElementById("clock");
const rnd=(n)=>{{const x=Math.sin(n*127.1+311.7)*43758.5453;return x-Math.floor(x);}};
const inside=(list,t)=>list.some(([a,b])=>t>=a&&t<b);
function draw(t){{
  rain.clearRect(0,0,W,H);
  if(inside(WET,t)){{rain.strokeStyle="rgba(190,225,235,.30)";rain.lineWidth=2;rain.beginPath();
    for(let i=0;i<150;i++){{const v=2300+rnd(i)*1300,L=60+rnd(i+9)*90,span=H+300,y=(rnd(i+50)*span+t*v)%span-200,x=rnd(i+Math.floor((rnd(i+50)*span+t*v)/span)*31)*(W+200)-y*.08;rain.moveTo(x,y);rain.lineTo(x-L*.08,y+L);}}
    rain.stroke();}}
  wave.clearRect(0,0,520,110);
  const c=CALLER.find(([a,b])=>t>=a&&t<b);
  if(c){{const e=Math.min(1,(t-c[0])*6,(c[1]-t)*6);wave.fillStyle="#ffc65c";for(let i=0;i<40;i++){{const f=Math.floor(t*14);const k=t*14-f;const a=rnd(i*7+f*13)*(1-k)+rnd(i*7+(f+1)*13)*k;const q=6+a*a*96*e*(1-Math.abs(i-19.5)/24);wave.fillRect(i*13,55-q/2,6,q);}}}}
  const s=Math.max(0,Math.floor(t-CALL));
  clock.textContent=t<CALL?IDLE:"● HAT AÇIK "+String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0");
}}
const st={{t:0}};
tl.fromTo(st,{{t:0}},{{t:{total},duration:{total},ease:"none",onUpdate:()=>draw(st.t)}},0);
draw(0);
window.__timelines=window.__timelines||{{}};window.__timelines["main"]=tl;
</script></body></html>
"""


def build(ep: dict, voice: Path, sfx: Path, project: Path) -> float:
    lines, total = build_timeline(ep, voice)
    shots = build_shots(lines, total)
    (project / "assets").mkdir(parents=True, exist_ok=True)
    mix(ep, lines, shots, total, sfx, project / "assets" / "mix.wav")
    (project / "index.html").write_text(page(ep, lines, shots, total), encoding="utf-8")
    print(f"{total:.1f} s, {len(shots)} shots")
    return total
