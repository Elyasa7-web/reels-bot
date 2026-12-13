"""run from story_bot/:  python -m unittest discover tests"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import align  # noqa: E402
import api  # noqa: E402
import build_film  # noqa: E402
import cover  # noqa: E402
import narrate  # noqa: E402
import run  # noqa: E402
import write_story as ws  # noqa: E402
import youtube  # noqa: E402

SEASON = json.loads((HERE / "seasons" / "s01.json").read_text(encoding="utf-8"))
EP = {**json.loads((HERE / "episodes" / "s01e01.json").read_text(encoding="utf-8")), "id": "s01e01", "n": 1}
SCRIPT = {**{k: EP[k] for k in ("title", "choices", "summary", "like", "hook", "teaser", "tags")},
          "lines": [{k: v for k, v in ln.items() if k in ("who", "text", "card")} for ln in EP["lines"][:-1]]}
BOARD = {"order": [ln["scene"] for ln in EP["lines"][:-1]], "scenes": EP["scenes"]}
RESULT = {"winner": "KOŞ", "votes": {"KAL": 1, "KOŞ": 3}, "total": 4, "percent": 75, "byAudience": True}


def spoken(text: str) -> dict:
    n = len(text)
    return {"character_start_times_seconds": [k * .07 for k in range(n)], "character_end_times_seconds": [(k + 1) * .07 for k in range(n)]}


def film_lines() -> list:
    t, out = 0.15, []
    for i, ln in enumerate(EP["lines"]):
        words = [(w, t + k * .4, t + k * .4 + .35) for k, w in enumerate(ln["text"].split())]
        out.append({**ln, "i": i, "start": t, "end": words[-1][2], "words": words})
        t = words[-1][2] + .3
    return out


class Story(unittest.TestCase):
    def test_hand_written_episode_passes_the_rules_for_new_ones(self):
        self.assertEqual([p for p in ws.check_board(BOARD, len(SCRIPT["lines"]), SEASON["cast"]) if "different scenes" not in p], [])   # it is shorter
        self.assertEqual([p for p in ws.check_script(SCRIPT, SEASON["cast"]) if "Toplam" not in p and "satır var" not in p], [])
        self.assertEqual(ws.check_season(SEASON), [])
        for ln in EP["lines"]:
            self.assertTrue((HERE / "episodes" / "s01e01" / f"{ln['scene']}.jpg").exists(), ln["scene"])

    def test_bad_scripts_are_sent_back(self):
        for change, word in (({"choices": ["GİT", "GİTME"]}, "başlangıcı"), ({"choices": ["KAL"]}, "iki kelime"), ({"title": ""}, "title"),
                             ({"teaser": ["Kısa."]}, "teaser"), ({"tags": ["#Gizem", "iki kelime"]}, "tags")):
            self.assertIn(word, " ".join(ws.check_script({**SCRIPT, **change}, SEASON["cast"])))
        self.assertIn("KONUŞ", " ".join(ws.check_script(SCRIPT, SEASON["cast"], ["KONUŞ", "KAPAT"])))
        bad = copy.deepcopy(SCRIPT)
        bad["lines"][3]["text"] = 'Elif "gel" diyor 你.'
        self.assertIn("4. satırda işaret", " ".join(ws.check_script(bad, SEASON["cast"])))

    def test_writer_gets_the_problem_and_a_second_chance(self):
        answers, sent = iter(["çöp", 'Tabii: {"a": 1}']), []

        def fake(_m, _a, body):
            sent.append(body["messages"])
            return {"text": next(answers)}
        with mock.patch.object(api, "call_json", fake):
            self.assertEqual(ws.ask([{"role": "user", "content": "x"}], lambda d: []), {"a": 1})
        self.assertIn("JSON hatalı", sent[1][-1]["content"])

    def test_assembled_episode_ends_with_the_vote(self):
        ep = ws.assemble(SCRIPT, BOARD, SEASON, False)
        self.assertEqual(ep["lines"][-1]["text"], ws.vote_line(EP["choices"]))
        self.assertEqual(ep["lines"][-1]["scene"], "vote")

    def test_prompt_holds_the_decision_but_only_after_the_first_episode(self):
        past = [{"id": "s01e01", "n": 1, "title": "Adres", "summary": "Özet.", "choices": ["KAL", "KOŞ"], "result": RESULT}]
        self.assertIn("SEYİRCİNİN KARARI: KOŞ", ws.script_prompt(SEASON, 2, past, RESULT))
        self.assertIn("KONUŞ", ws.script_prompt(SEASON, 9, past, RESULT))

    def test_next_episode_numbers(self):
        def last(i, n):
            return {"last": {"id": i, "n": n}, "result": RESULT, "season": SEASON, "episodes": []}
        with mock.patch.object(api, "call"), mock.patch.object(run, "write_episode", lambda s, k, *_: {"k": k}), \
                mock.patch.object(run, "write_season", lambda s, w: {**SEASON, "n": 2}):
            self.assertEqual(run.next_episode({"last": None})[1]["id"], "s01e01")
            self.assertEqual([run.next_episode(last("s01e01", 1))[1][k] for k in ("id", "n")], ["s01e02", 2])
            self.assertEqual([run.next_episode(last("s01e10", 10))[1][k] for k in ("id", "n")], ["s02e01", 11])
            self.assertEqual(run.next_episode({**last("s01e10", 10), "season": {**SEASON, "n": 2}})[1]["id"], "s02e01")
            with self.assertRaises(RuntimeError):
                run.next_episode({**last("s01e01", 1), "result": None})


class Voice(unittest.TestCase):
    def test_lines_are_cut_at_their_own_words(self):
        texts = ["Bir iki.", "Üç dört beş."]
        text, starts = narrate.script(texts, "[slow] ")
        segs = narrate.cut(texts, starts, spoken(text))
        self.assertEqual([len(s["words"]) for s in segs], [2, 3])
        self.assertLess(segs[0]["to"], segs[1]["words"][0][0] + 1e-6)
        self.assertAlmostEqual(segs[1]["words"][0][0], starts[1] * .07)

    def test_other_model_only_when_the_model_is_missing_and_without_tags(self):
        sent = []

        def fake(_m, _a, body):
            sent.append((body["model"], body["text"]))
            if body["model"] == "eleven_v4":
                raise api.ApiError(502, why)
            return {"audio_base64": "", "alignment": spoken(body["text"])}
        with mock.patch.object(api, "call_json", fake):
            why = "ElevenLabs 400: model not available"
            narrate.record(["Merhaba."], narrate.NARRATOR)
            self.assertEqual(sent[-1], ("eleven_multilingual_v2", "Merhaba."))
            sent.clear()
            why = "ElevenLabs 401: quota_exceeded"
            self.assertRaises(api.ApiError, narrate.record, ["Merhaba."], narrate.NARRATOR)
            self.assertEqual(len(sent), 1)


class Align(unittest.TestCase):
    TEXTS = ["Saat üçü on yedi geçiyor.", "Açıyorsun."]

    def test_words_keep_their_times_even_when_misheard(self):
        heard = [("Saat", 1, 1.4), ("3'ü", 1.5, 1.8), ("on", 1.9, 2), ("yedi", 2.1, 2.4), ("geçiyor.", 2.5, 3), ("Açıyorsun.", 4, 5)]
        lines = align.match(self.TEXTS, heard)
        self.assertEqual([len(x) for x in lines], [5, 1])
        self.assertAlmostEqual(lines[0][0][0], 1)
        self.assertAlmostEqual(lines[1][0][0], 4)
        flat = [t for line in lines for w in line for t in w]
        self.assertEqual(flat, sorted(flat))
        self.assertTrue(1.4 <= lines[0][1][0] < lines[0][1][1] <= 1.9 + 1e-6)

    def test_another_text_is_refused(self):
        with self.assertRaises(RuntimeError):
            align.match(self.TEXTS, [("Merhaba", 0, 1), ("dünya", 1, 2)])


class Make(unittest.TestCase):
    def test_owner_gets_the_texts_when_the_bot_has_no_voice(self):
        calls, ep = [], {**EP, "id": "s01e02", "n": 2}
        with mock.patch.object(api, "call_json", lambda *a, **k: {"voice": False}), mock.patch.object(run, "next_episode", lambda _c: (SEASON, ep)), \
                mock.patch.object(api, "call", lambda *a, **k: calls.append(a)), mock.patch.object(run, "film") as film:
            run.make()
            film.assert_not_called()
        saved = next(a[2] for a in calls if a[1] == "story/episode")
        self.assertEqual((saved["status"], [s["who"] for s in saved["scripts"]]), ("voice", ["n", "elif"]))
        self.assertTrue(saved["caption"].startswith("112'ye Kendi Evinden Çağrı Geldi | Karar Hattı 2\n\n"))

    def test_cover(self):
        page = cover.cover_page(EP)
        for part in ("ADRES", "1. BÖLÜM", "KAL", "KOŞ"):
            self.assertIn(part, page)
        self.assertEqual(cover.cover_scene({**EP, "cover": None}), "shadow")


class Caption(unittest.TestCase):
    def test_layout(self):
        text = run.caption(EP)
        for part in ("Sen olsan ne yapardın?\nYorumlara tek kelime yaz: KAL ya da KOŞ.", "2. bölüm yakında. Takip et, kaçırma.\n#gerilim #gizem"):
            self.assertIn(part, text)
        self.assertEqual(text.count("#"), 5)

    def test_last_episode_of_a_season_asks_for_the_next_story(self):
        text = run.caption({**EP, "last": True})
        self.assertIn("Sıradaki hikâye hangisi olsun?", text)
        self.assertNotIn("2. bölüm", text)

    def refresh(self, **saved) -> list:
        puts, old = [], {"id": "s01e01", "n": 1, "status": "ready", "asset": 7, "caption": "eski", "created": "x", "episode": {}, **saved}
        with mock.patch.object(api, "call_json", lambda *a, **k: old), mock.patch.object(api, "call", lambda *a, **k: puts.append(a[2])):
            run.captions()
        return puts

    def test_only_a_waiting_episode_gets_a_new_description(self):
        new = self.refresh()[0]
        self.assertEqual((new["asset"], new["status"], new["caption"]), (7, "ready", run.caption(EP)))
        self.assertEqual(self.refresh(status="published"), [])
        self.assertEqual(self.refresh(caption=run.caption(EP)), [])


class Film(unittest.TestCase):
    def page(self, **more) -> str:
        lines = film_lines()
        total = lines[-1]["end"] + 2
        return build_film.page({**EP, **more}, lines, build_film.build_shots(lines, total), total)

    def test_vote_result_is_only_claimed_when_the_audience_chose_it(self):
        self.assertNotIn('id="res"', self.page())
        self.assertIn("SEYİRCİ SEÇTİ: KOŞ", self.page(result=RESULT))
        own = self.page(result={**RESULT, "winner": "KAL", "byAudience": False, "percent": 25})
        self.assertIn("KARAR: KAL", own)
        self.assertNotIn("%25", own)

    def test_like_vote_and_follow_are_on_screen(self):
        page = self.page()
        for part in ('id="like"', "Kız için bir kalp bırak", 'id="vote"', "+ TAKİP ET", "2. BÖLÜM BURADA", "<b>14</b> dk"):
            self.assertIn(part, page)

    def test_captions_never_overlap(self):
        caps = build_film.caption_groups(film_lines())
        self.assertTrue(all(a["start"] < a["end"] <= b["start"] + 1e-9 for a, b in zip(caps, caps[1:])))


class Publish(unittest.TestCase):
    def publish(self, instagram, youtube_, **saved):
        """Runs publish with fake places; returns the ids it reported, the comments and the last status."""
        puts, said, status = [], [], []
        ep = {"id": "s01e01", "n": 1, "choices": ["KAL", "KOŞ"], "status": "ready", **saved}

        def place(answer):
            return mock.Mock(side_effect=answer if isinstance(answer, Exception) else None, return_value=answer)
        self.ig, self.yt = place(instagram), place(youtube_)
        places = (("Instagram", "media_id", self.ig, lambda i, t: said.append(i)), ("YouTube", "youtube_id", self.yt, lambda i, t: said.append(i)))
        with mock.patch.object(api, "call_json", lambda *a, **k: ep), mock.patch.object(api, "call", lambda *a, **k: puts.append(a[2])), \
                mock.patch.object(api, "status", lambda t, **k: status.append((t, k.get("error", False)))), mock.patch.object(run, "PLACES", places):
            run.publish("s01e01")
        return puts, said, status[-1]

    def test_one_press_posts_to_both(self):
        puts, said, (text, error) = self.publish("111", "abc")
        self.assertEqual(puts[-1], {"media_id": "111", "youtube_id": "abc"})
        self.assertEqual(said, ["111", "abc"])
        self.assertIn("Instagram ve YouTube", text)
        self.assertFalse(error)

    def test_a_place_that_has_it_is_left_alone(self):
        puts, _, _ = self.publish("999", "abc", status="published", media_id="111")
        self.ig.assert_not_called()
        self.assertEqual(puts, [{"media_id": "111", "youtube_id": "abc"}])
        with self.assertRaises(RuntimeError):
            self.publish("999", "xyz", status="published", media_id="111", youtube_id="abc")

    def test_one_failure_does_not_stop_the_other(self):
        puts, _, (text, error) = self.publish(RuntimeError("bozuk"), "abc")
        self.assertEqual(puts, [{"youtube_id": "abc"}])
        self.assertIn("Instagram olmadı: bozuk", text)
        self.assertTrue(error)
        self.assertRaises(RuntimeError, self.publish, None, None)

    def test_youtube_details(self):
        d = youtube.details("a" * 120, run.caption(EP, "Abone ol"), ["hikaye"])
        self.assertEqual(len(d["snippet"]["title"]), 100)
        self.assertIn("Abone ol, kaçırma.", d["snippet"]["description"])
        self.assertTrue(d["status"]["containsSyntheticMedia"])
        self.assertFalse(d["status"]["selfDeclaredMadeForKids"])


if __name__ == "__main__":
    unittest.main()
