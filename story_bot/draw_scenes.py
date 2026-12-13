"""Draws the scenes of an episode with FLUX.2 klein (Cloudflare Workers AI, through the Worker).

A scene with one person of the cast gets that person's portrait as reference, so faces
stay the same. Every picture is looked at by a second model; a bad one is drawn again.
"""
import base64
import io
import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

import api

HERE = Path(__file__).resolve().parent
SIZE = (864, 1536)
REF_MAX = 504           # the model accepts reference pictures up to 512x512
TRIES = 3
QUESTION = ('This is one picture of a graphic novel. It should show: "{p}" '
            "Is there a clear mistake: readable letters or words, extra or melted hands, arms or heads, "
            "or a completely different subject? Small differences are fine. "
            'Answer only with JSON: {{"ok": true or false, "why": "few words"}}')


def _multipart(fields: dict, image: bytes | None) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    if image:
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="input_image_0"; filename="r.jpg"\r\n'
                     f'Content-Type: image/jpeg\r\n\r\n'.encode() + image + b"\r\n")
    return b"".join(parts) + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def _small(data: bytes, side: int = REF_MAX) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((side, side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def paint(prompt: str, seed: int, ref: bytes | None = None) -> bytes:
    if ref:
        prompt = f"New scene with the same person and clothes as in image 0, different camera angle. {prompt}"
    body, ctype = _multipart({"prompt": prompt, "width": SIZE[0], "height": SIZE[1], "seed": seed}, _small(ref) if ref else None)
    return api.call("POST", "ai/paint", body, ctype=ctype, timeout=180)


def flaw(picture: bytes, prompt: str) -> str | None:
    """What is wrong with the picture, or None. A check that fails never stops the episode."""
    try:
        text = api.call_json("POST", "ai/look", {"image": base64.b64encode(_small(picture, 768)).decode(),
                                                 "question": QUESTION.format(p=prompt)})["text"]
        answer = json.loads(re.search(r"\{.*?\}", text, re.S).group())
        return None if answer.get("ok") is not False else str(answer.get("why"))
    except (api.ApiError, AttributeError, ValueError, KeyError) as e:
        print("  not checked:", e)
        return None


def cast_pictures(season: dict, style: str) -> dict:
    """Portraits of the cast; drawn once per season, then kept in the Worker's memory."""
    out = {}
    for name, who in season["cast"].items():
        key = f"s{season['n']:02d}-{name}"
        try:
            out[name] = api.call("GET", "story/cast", id=key)
            continue
        except api.ApiError as e:
            if e.code != 404:
                raise
        out[name] = (HERE / who["picture"]).read_bytes() if who.get("picture") else \
            paint(f"Character portrait of {who['desc']}, upper body, calm face, plain dark background. {style}", 11)
        api.call("PUT", "story/cast", out[name], ctype="image/jpeg", id=key)
    return out


def draw_all(ep: dict, season: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    portraits = cast_pictures(season, ep["style"])

    def one(job: tuple[int, str]) -> None:
        k, name = job
        scene = ep["scenes"][name]
        people = [c for c in scene.get("cast", []) if c in portraits]
        for attempt in range(TRIES):
            # the last try goes without reference: a copied portrait is the usual mistake
            ref = portraits[people[0]] if len(people) == 1 and attempt < TRIES - 1 else None
            picture = paint(f"{scene['p']} {ep['style']}", 100 * (ep["n"] + attempt) + k, ref)
            why = flaw(picture, scene["p"])
            (out / f"{name}.jpg").write_bytes(picture)
            print(f"  {name}: {why or 'ok'}", flush=True)
            if not why:
                return
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, enumerate(ep["scenes"])))
