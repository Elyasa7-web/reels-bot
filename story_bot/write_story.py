"""Writes the next episode from the season's plan and the decision picked in the panel."""
import json
import re

import api
from turkish import lower, title, upper

LINES, CHARS, LINE_MAX, FIRST_MAX, SCENES = (15, 22), (780, 1080), 135, 90, (12, 20)
SOUNDS = ("telefon", "klavye", "tik", "vurus")
TRIES = 4
STYLE = ("Graphic novel illustration, bold black ink outlines, deep navy shadows, muted teal midtones, a single warm amber "
         "light source, halftone print texture, film grain, cinematic vertical composition with the subject in the middle "
         "of the frame, clean surfaces without any lettering.")
SYSTEM = """Sen Türkiye'nin en iyi gerilim senaristisin. Instagram'da her bölümü bir seçimle biten "KARAR HATTI" serisini yazıyorsun.
Nasıl yazarsın:
- İkinci tekil şahıs ("sen"), şimdiki zaman. Kısa, sade, günlük Türkçe. Çoğu cümle 3-9 kelime. Çeviri kokan, süslü cümle yok.
- İlk cümle tek başına merak uyandırır. "Geçen bölümde" gibi özet yok, doğrudan olayın içine girer.
- Somut ayrıntı: bir ses, bir nesne, bir sayı. "Korkuyorsun" demez, korkutan şeyi gösterir.
- Her 3-4 cümlede yeni bir bilgi gelir. Sona doğru her şeyin anlamını değiştiren bir gerçek çıkar.
- Sondaki iki seçenek de mantıklı ve ikisinin de ağır bir bedeli var. Doğru cevap belli olmaz.
- Kan, işkence, cinsellik, intihar, çocuğa zarar, gerçek kişi ve marka yok. Gerilim sessizlikten gelir.
- Daha önce söylenen hiçbir bilgiyle çelişmez. Serinin büyük sırrını, planda sırası gelmeden açık etmez."""


def ask(messages: list[dict], check, temperature: float = 0.8) -> dict:
    """Asks for JSON until check(answer) finds nothing wrong; errors are sent back to the writer."""
    talk, problems = list(messages), []
    for _ in range(TRIES):
        text = api.call_json("POST", "ai/write", {"messages": talk, "temperature": temperature})["text"]
        try:
            data = json.loads(text[text.index("{"):text.rindex("}") + 1])
            problems = check(data)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            problems = [f"JSON hatalı ya da eksik: {e}"]
        if not problems:
            return data
        print("  yeniden:", "; ".join(problems), flush=True)
        talk = [*messages, {"role": "assistant", "content": text},
                {"role": "user", "content": "Şunları düzelt ve bütün JSON'u yeniden ver:\n- " + "\n- ".join(problems)}]
    raise RuntimeError("Hikâye yazılamadı: " + "; ".join(problems))


# ------------------------------------------------------------------ checks
def check_choices(choices) -> list[str]:
    if not isinstance(choices, list) or len(choices) != 2:
        return ["choices iki kelime olmalı"]
    if any(not re.fullmatch(r"[A-ZÇĞİÖŞÜ]{2,9}", str(c)) for c in choices):
        return [f"Seçenekler büyük harfle tek kelimelik emir olmalı, ör. KAL: {choices}"]
    a, b = map(lower, choices)
    return ["Seçenekler birbirinin başlangıcı olamaz"] if a.startswith(b) or b.startswith(a) else []


def check_line(k: int, x: dict, cast: dict) -> list[str]:
    out, text = [], x["text"]
    if x["who"] != "n" and x["who"] not in cast:
        out.append(f"{k}. satır: who '{x['who']}' yok; n ya da {list(cast)}")
    if not text.strip() or len(text) > LINE_MAX:
        out.append(f"{k}. satır 1-{LINE_MAX} harf olmalı")
    if re.search(r"[\[\]{}<>*#_\"“”]|[^\x00-\x7FçğıöşüÇĞİÖŞÜâîûÂÎÛ’…]", text):
        out.append(f"{k}. satırda işaret, tırnak ya da yabancı harf var")
    if x.get("card") and (len(x["card"]) > 22 or not re.search(r"[.!?] ", text)):
        out.append(f"{k}. satır: card en fazla 22 harf; satırın ilk cümlesi kartta yazanı söyler, arkasından bir cümle daha gelir")
    return out


def check_script(d: dict, cast: dict, fixed: list | None = None) -> list[str]:
    lines, out = d["lines"], check_choices(d["choices"])
    if fixed and d["choices"] != fixed:
        out.append(f"choices tam olarak {fixed} olmalı")
    if not LINES[0] <= len(lines) <= LINES[1]:
        out.append(f"{len(lines)} satır var, {LINES[0]}-{LINES[1]} olmalı")
    total = sum(len(x["text"]) for x in lines)
    if not CHARS[0] <= total <= CHARS[1]:
        out.append(f"Toplam {total} harf, {CHARS[0]}-{CHARS[1]} arası olmalı")
    if lines and len(lines[0]["text"]) > FIRST_MAX:
        out.append(f"İlk satır en fazla {FIRST_MAX} harf olmalı")
    for k, x in enumerate(lines, 1):
        out += check_line(k, x, cast)
    if sum(1 for x in lines if x.get("card")) > 4:
        out.append("En fazla 4 card olabilir")
    for key, most in (("title", 24), ("summary", 500), ("like", 34), ("hook", 60)):
        if not 2 <= len(str(d.get(key) or "")) <= most:
            out.append(f"{key} 2-{most} harf olmalı")
    return out + check_teaser(d)


def check_teaser(d: dict) -> list[str]:
    """The texts of the Instagram description."""
    teaser, tags, out = d.get("teaser"), d.get("tags"), []
    if not isinstance(teaser, list) or len(teaser) != 2 or any(not isinstance(p, str) or not 30 <= len(p) <= 190 for p in teaser):
        out.append("teaser 2 paragraf olmalı, her biri 30-190 harf")
    if not isinstance(tags, list) or len(tags) != 2 or any(not re.fullmatch(r"[a-zçğıöşü]{3,20}", str(t)) for t in tags):
        out.append("tags 2 etiket olmalı: küçük harf, boşluksuz, # işaretsiz")
    return out


def check_board(d: dict, n_lines: int, cast: dict) -> list[str]:
    scenes, order, out = d["scenes"], d["order"], []
    if len(order) != n_lines:
        out.append(f"order has {len(order)} names, it needs exactly {n_lines} (one per script line)")
    if not SCENES[0] <= len(set(order)) <= SCENES[1]:
        out.append(f"{len(set(order))} different scenes, it must be {SCENES[0]}-{SCENES[1]}")
    out += [f"scene '{s}' is not described" for s in dict.fromkeys([*order, "vote"]) if s not in scenes]
    for name, s in scenes.items():
        if not re.fullmatch(r"[a-z][a-z0-9]{1,20}", name):
            out.append(f"scene name '{name}' must be small English letters")
        if not 60 <= len(s["p"]) <= 600:
            out.append(f"{name}: p must have 60-600 characters")
        out += [f"{name}: unknown cast '{c}'" for c in s.get("cast", []) if c not in cast]
    return out


# ------------------------------------------------------------------ writing
def vote_line(choices: list, last: bool = False) -> str:
    end = "yeni hikâyeyi" if last else "devamını"
    return f"Yorumlara tek kelime yaz. {title(choices[0])}, ya da {lower(choices[1])}. Takip et, {end} çoğunluk belirleyecek."


def script_prompt(season: dict, k: int, episodes: list, result: dict) -> str:
    plan = season["plan"][k - 1]
    past = "\n".join(f"{e['n']}. bölüm ({e['title']}): {e['summary']} Seçenekler {'/'.join(e['choices'])}, karar: {(e.get('result') or {}).get('winner')}"
                     for e in episodes if e["id"].startswith(f"s{season['n']:02d}"))
    coming = "\n".join(f"- {p['title']}: {p['beat']}" for p in season["plan"][k:k + 2]) or "Bu sezonun son bölümü."
    speakers = ", ".join(f'"{c}"' for c in season["cast"])
    decision = f"SEYİRCİNİN KARARI: {result['winner']}. Bölüm bu kararın hemen sonrasında başlar, karar gerçekten uygulanır ve bedeli görülür."
    return f"""SEZON: {season['title']}
KONU: {season['premise']}
BÜYÜK SIR (seyirciye sırası gelmeden söyleme): {season['truth']}
SON: {season['ending']}
KURALLAR: {season['rules']}

ŞİMDİYE KADAR:
{past or 'Henüz bölüm yok, bu ilk bölüm. Kahramanı, yeri ve sırrı 3 cümlede kur.'}

YAZACAĞIN BÖLÜM: {plan['title']}
BU BÖLÜMDE OLACAKLAR: {plan['beat']}
{decision if past else ''}
SONRAKİ BÖLÜMLER (açık etme, zemin hazırla):
{coming}
{f"Seçenekler tam olarak {plan['choices']} olmalı." if plan.get('choices') else ''}

{LINES[0] + 1}-{LINES[1] - 2} satır, toplam {CHARS[0] + 70}-{CHARS[1] - 60} harf yaz. who: "n" anlatıcı, konuşan kişi {speakers}. Kişiler 2-4 kez, çok kısa konuşur.
Sona yakın iki satır iki seçeneğin bedelini anlatır. Son satır nefes kesen bir an olur. "Yorum yaz" deme, onu ben ekliyorum.
Tırnak işareti kullanma. 2 ya da 3 satıra "card" koy: ekranda büyük yazılacak 1-3 kelime; o satırın İLK cümlesi aynen o kelimelerdir.
Sadece şu JSON'u ver:
{{"title":"{plan['title']}","choices":["KAL","KOŞ"],"lines":[{{"who":"n","text":"..."}},{{"who":"n","text":"İkinci işaret. ...","card":"İKİNCİ İŞARET"}}],
"summary":"bu bölümde ne oldu, 2-3 cümle","hook":"Instagram açıklamasının başlığı: bu bölümün en çarpıcı olayı, en fazla 55 harf, ör. 112'ye Kendi Evinden Çağrı Geldi","teaser":["1-2 kısa cümle: sen neredesin, ne oldu","1-2 kısa cümle: iki seçeneği zorlaştıran şey ve merak, sonucu söyleme"],"tags":["konuya uygun tek kelime","bir tane daha"],"like":"hikâyeye bağlı, en fazla 5 kelimelik kibar beğeni isteği, ör. Elif için bir kalp bırak"}}"""


def write_script(season: dict, k: int, episodes: list, result: dict) -> dict:
    """Draft, then one pass as a strict editor. k: episode inside the season, from 1."""
    talk = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": script_prompt(season, k, episodes, result)}]

    def check(d: dict) -> list[str]:
        return check_script(d, season["cast"], season["plan"][k - 1].get("choices"))
    draft = ask(talk, check)
    return ask([*talk, {"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)}, {"role": "user", "content":
                "Şimdi sert bir editör ol. Doğal olmayan Türkçe, boş cümle, çelişki, zayıf ilk cümle ve kolay seçim varsa düzelt. "
                "Aynı kurallarla bütün JSON'u yeniden ver, açıklama yazma."}], check, 0.5)


def storyboard(script: dict, season: dict) -> dict:
    cast = {k: v["desc"] for k, v in season["cast"].items()}
    texts = "\n".join(f"{k}. [{x['who']}] {x['text']}" for k, x in enumerate(script["lines"], 1))
    prompt = f"""You are the storyboard artist of a dark Turkish graphic novel. Story: {season['premise']}
Characters (repeat this description word for word when the person is visible): {json.dumps(cast, ensure_ascii=False)}
Script lines:
{texts}

Choose one picture per line. Consecutive lines may share a scene, and a scene may come back. {SCENES[0] + 2}-{SCENES[1] - 2} different scenes plus "vote".
Each "p" is 1-3 plain English sentences: subject, action, place, light, camera distance. Vary the distance: extreme close-up, wide, from above, floor level.
Show objects and places often; at most half of the pictures show a person. Nobody is hurt, no blood. Never ask for text, letters, numbers, signs or screens with writing.
"vote" shows the two choices {script['choices']} as two light sources, teal on the left and amber on the right.
"cast": names of visible characters ([] when only hands, a silhouette or nobody). "rain": true only outdoors in rain.
"sound" (optional, at most 6 scenes): telefon = phone rings, klavye = typing, tik = a switch, vurus = deep hit for a shock.
Answer only with JSON: {{"order":["room","house",... one scene name per script line],"scenes":{{"room":{{"p":"...","cast":["{next(iter(cast))}"],"rain":false,"sound":"tik"}},"vote":{{"p":"...","cast":[]}}}}}}"""
    return ask([{"role": "user", "content": prompt}], lambda d: check_board(d, len(script["lines"]), cast), 0.6)


def assemble(script: dict, board: dict, season: dict, last: bool) -> dict:
    """Script + pictures → the episode file that the film is built from."""
    lines = [{"who": x["who"], "scene": s, "text": x["text"].strip(), **({"card": upper(x["card"])} if x.get("card") and k else {})}
             for k, (x, s) in enumerate(zip(script["lines"], board["order"]))]
    lines.append({"who": "n", "scene": "vote", "text": vote_line(script["choices"], last)})
    scenes = {}
    for name in dict.fromkeys(x["scene"] for x in lines):
        s = board["scenes"][name]
        scenes[name] = {"p": s["p"], "cast": s.get("cast", []), "rain": s.get("rain") is True,
                        **({"sound": s["sound"]} if s.get("sound") in SOUNDS else {})}
    return {"season": season["n"], "clock": season["clock"], "style": STYLE, "lines": lines, "scenes": scenes,
            **{k: script[k] for k in ("title", "choices", "summary", "like", "hook", "teaser", "tags")}, "last": last}


def write_episode(season: dict, k: int, episodes: list, result: dict) -> dict:
    script = write_script(season, k, episodes, result)
    return assemble(script, storyboard(script, season), season, k == len(season["plan"]))


# ------------------------------------------------------------------ new season
def check_season(d: dict) -> list[str]:
    out = [f"{k} eksik ya da kısa" for k in ("title", "premise", "truth", "ending", "rules") if len(str(d.get(k) or "")) < 3]
    if not re.fullmatch(r"\d\d:\d\d", str(d.get("clock"))):
        out.append("clock 03:17 gibi olmalı")
    if not 1 <= len(d["cast"]) <= 3 or any(not re.fullmatch(r"[a-z]{2,20}", c) or c == "n" or len(v["desc"]) < 25 for c, v in d["cast"].items()):
        out.append("cast 1-3 kişi; ad küçük İngilizce harf, desc ayrıntılı İngilizce görünüş")
    if not 7 <= len(d["plan"]) <= 10 or any(len(p.get("beat", "")) < 40 or not p.get("title") for p in d["plan"]):
        out.append("plan 7-10 bölüm; her birinde title ve en az 40 harflik beat")
    elif check_choices(d["plan"][-1].get("choices")):
        out.append("Son bölümün choices alanı sonraki sezonun iki konusunu tek kelimeyle vermeli")
    return out


def write_season(old: dict, winner: str) -> dict:
    """The last vote of a season chooses the subject of the next one."""
    prompt = f"""Serinin {old['n']}. sezonu bitti. Son bölümün planı: {old['plan'][-1]['beat']}
Seyirci yeni sezon için şunu seçti: {winner}.
Yeni sezonun planını yap. Eski sezonla aynı sır, aynı tür son olmasın. Eski sır: {old['truth']}
Kahraman yine "sen", adı ve cinsiyeti söylenmez. Tek gecede, az mekânda geçer. 8-9 bölüm. Her bölümün beat'i yeni bir gerçek ortaya çıkarır ve seyircinin her kararıyla çalışır.
Son bölümün beat'i hikâyeyi kapatır ve seyirciye bir sonraki sezon için iki yeni konu sunar; choices alanı bu iki konunun tek kelimelik adıdır.
Sadece JSON: {{"title":"","clock":"02:40","premise":"","truth":"","ending":"iki olası son","rules":"","cast":{{"hero":{{"desc":"detailed English look: age group, hair, clothes"}},"other":{{"desc":"...","voice":"child ya da adult"}}}},"plan":[{{"title":"","beat":""}},{{"title":"","beat":"","choices":["",""]}}]}}"""
    return {**ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], check_season, 0.9), "n": old["n"] + 1}
