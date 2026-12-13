"""The cover of an episode: its strongest picture, the number, the title and the two choices.

The profile grid shows only the middle 1080x1440 of a Reel cover, so all text stays inside it.
"""
import html
import shutil
from pathlib import Path

from turkish import upper

LONGEST = 900                                               # width of the title in px
LETTER = 0.74                                               # average width of a capital, in font sizes


def cover_scene(ep: dict) -> str:
    """The cliffhanger picture just before the vote, if the episode doesn't name one."""
    return ep.get("cover") or ep["lines"][-2]["scene"]


def title_size(title: str) -> int:
    longest = max(len(w) for w in title.split())
    return min(190, int(LONGEST / (LETTER * max(longest, len(title) / 2))))


def cover_page(ep: dict) -> str:
    title, (a, b) = upper(ep["title"]), ep["choices"]
    return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script><style>
*{{margin:0;box-sizing:border-box}}html,body{{width:1080px;height:1920px;overflow:hidden;background:#05080e}}
#root{{position:relative;width:1080px;height:1920px;overflow:hidden;font-family:"Montserrat",sans-serif;color:#f4efe4;font-weight:900;text-align:center}}
img{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
.shade{{position:absolute;inset:0;background:linear-gradient(rgba(5,8,14,.75) 10%,transparent 34%,transparent 48%,rgba(5,8,14,.94) 78%)}}
.n{{position:absolute;top:290px;left:0;right:0;font-size:54px}}.n span{{background:#f2a33a;color:#0a0f16;border-radius:8px;padding:12px 34px;display:inline-block}}
.t{{position:absolute;left:60px;right:60px;bottom:470px;font-size:{title_size(title)}px;line-height:1.02;text-shadow:0 6px 0 rgba(0,0,0,.7),0 0 40px #000}}
.c{{position:absolute;bottom:300px;left:0;right:0;display:flex;gap:26px;justify-content:center;align-items:center;font-size:58px}}.c b{{border-radius:14px;padding:14px 40px;color:#0a0f16}}
</style></head><body><div id="root" data-composition-id="main" data-start="0" data-duration="1" data-width="1080" data-height="1920">
<img src="assets/cover.jpg" alt=""><div class="shade"></div><div class="n"><span>{ep['n']}. BÖLÜM</span></div><div class="t">{html.escape(title)}</div>
<div class="c"><b style="background:#8fe0da">{html.escape(a)}</b>ya da<b style="background:#f2a33a">{html.escape(b)}</b></div></div>
<script>window.__timelines=window.__timelines||{{}};const tl=gsap.timeline({{paused:true}});tl.set({{}},{{}},1);window.__timelines["main"]=tl;</script></body></html>"""


def write_cover(ep: dict, pictures: Path, project: Path) -> None:
    (project / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy(pictures / f"{cover_scene(ep)}.jpg", project / "assets" / "cover.jpg")
    (project / "index.html").write_text(cover_page(ep), encoding="utf-8")
