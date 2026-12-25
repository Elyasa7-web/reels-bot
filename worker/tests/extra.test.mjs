// run from worker/:  node --test "tests/*.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";
import { fillReply, lastPart, looksLikeRequest, matchSong, parseInstagram, parseYouTube, requestsPanelApi } from "../src/requests.js";
import { buildPerformance, slotOf, stampDate, youtubeWarning } from "../src/performance.js";
import { parseRange, previewPending } from "../src/preview.js";
import { PANEL_HTML } from "../src/panel.js";

const SONGS = ["Red Hot Chili Peppers - Dani California.mp3", "Massive Attack - Angel.mp3", "Shucks.mp3"];

test("matches a comment to an uploaded song, and not on filler words", () => {
  assert.equal(matchSong("can you do dani california pls", SONGS), SONGS[0]);
  assert.equal(matchSong("Shucks!!", SONGS), SONGS[2]);
  assert.equal(matchSong("you are an angel of the official video music", SONGS), null);
});

test("sorts requests before other comments", () => {
  assert.ok(looksLikeRequest("Do Blinding Lights next"));
  assert.ok(looksLikeRequest("şunu yapar mısın"));
  assert.ok(looksLikeRequest("Ruby — kaiser chiefs"));
  assert.equal(matchSong("Ruby — kaiser chiefs", ["Kaiser Chiefs - Ruby (Official Video).mp3", ...SONGS]), "Kaiser Chiefs - Ruby (Official Video).mp3");
  assert.ok(!looksLikeRequest("what's the song name?"));
  assert.ok(!looksLikeRequest("so satisfying"));
});

test("drops our own comments and marks answered ones", () => {
  const c = (id, who) => ({ id, snippet: { authorChannelId: { value: who }, textOriginal: "x", publishedAt: "2026" } });
  const data = { items: [{ snippet: { topLevelComment: c("a", "ME") } },
    { snippet: { topLevelComment: c("b", "U") }, replies: { comments: [c("r", "ME")] } }, { snippet: { topLevelComment: c("d", "U") } }] };
  assert.deepEqual(parseYouTube(data, "ME").map((x) => [x.id, x.answered]), [["b", true], ["d", false]]);
  const ig = { data: [{ comments: { data: [{ id: 1, username: "me" }, { id: 2, username: "fan", text: "hi" }] } }, {}] };
  assert.deepEqual(parseInstagram(ig, "me").map((x) => x.id), ["2"]);
});

test("reply text gets the part number", () => assert.equal(fillReply("{part} is live", 20), "Part 20 is live"));

function fakeEnv(seed = {}) {
  const store = new Map(Object.entries(seed)), meta = new Map();
  return { store, KV: {
    get: async (k, t) => { const v = store.get(k); return v === undefined ? null : t === "json" ? JSON.parse(v) : v; },
    put: async (k, v, o) => { store.set(k, v); meta.set(k, o?.metadata); },
    delete: async (k) => store.delete(k),
    list: async ({ prefix }) => ({ list_complete: true, keys: [...store.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name, metadata: meta.get(name) })) }),
  } };
}
const post = (body) => new Request("https://x/", { method: "POST", body: JSON.stringify(body) });

test("approving answers the comment right away, once, with the Part number", async () => {
  const env = fakeEnv({ "auth:yt": JSON.stringify({ refresh: "r", clientId: "c", clientSecret: "s" }) });
  const calls = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => { calls.push([String(url), init]); return Response.json({ access_token: "t", id: "1" }); };
  const body = { action: "approve", platform: "youtube", id: "UgzABCDEFGHIJ", song: "Shucks.mp3", reply: "out in {part}" };
  try {
    assert.equal((await requestsPanelApi("requests", post(body), env)).status, 400);      // no Part: nothing is sent
    assert.equal(calls.length, 0);
    assert.deepEqual(await (await requestsPanelApi("requests", post({ ...body, part: 31 }), env)).json(), { ok: true, status: "done" });
    assert.equal((await requestsPanelApi("requests", post({ ...body, part: 31 }), env)).status, 409);
    const sent = calls.filter(([u]) => u.includes("/comments?"));
    assert.equal(sent.length, 1);
    assert.deepEqual(JSON.parse(sent[0][1].body).snippet, { parentId: "UgzABCDEFGHIJ", textOriginal: "out in Part 31" });
  } finally { globalThis.fetch = realFetch; }
});

test("last posted part ignores test videos", () => {
  assert.equal(lastPart([{ episode: 19 }, { episode: 20 }, { episode: null }, {}]), 20);
  assert.equal(lastPart(null), 0);
});

test("a song's Part is the last one plus its place among uploaded songs", () => {
  const js = PANEL_HTML.match(/const isUploaded[\s\S]*?\n}\n/)[0];
  const partOf = new Function("SONGS", "REQ", js + "return partOf;")(["A.mp3", "B.mp3", "C.mp3"], { lastPart: 20 });
  const queue = [{ song: "A.mp3" }, { song: "missing.mp3" }, { song: "B.mp3" }];
  assert.equal(partOf("A.mp3", queue), 21);
  assert.equal(partOf("B.mp3", queue), 22);
  assert.equal(partOf("C.mp3", queue), 23);
});

test("bad input is refused", async () => {
  const env = fakeEnv();
  for (const b of [{ platform: "x", id: "1" }, { action: "approve", platform: "youtube", id: "../../auth:yt", song: "a", reply: "b" },
    { action: "approve", platform: "instagram", id: "123456", song: "", reply: "b" }, { action: "retry", platform: "instagram", id: "123456" }]) {
    assert.equal((await requestsPanelApi("requests", post(b), env)).status, 400);
  }
  assert.equal(env.store.size, 0);
});

test("performance groups judged videos and keeps new ones out of the averages", () => {
  const h = (time, theme, ig, id) => ({ time, track: "s.mp3", theme, posts: { youtube: id }, stats: { ig_views: ig } });
  const history = [h("2026-12-10_085112", "gold", 100, "a"), h("2026-12-10_135107", "gold", 300, "b"), h("2026-12-12_085112", "neon", 9, "c"), { time: "2026-12-10_100000", track: "test.mp3" }];
  const yt = new Map(["a", "b", "c"].map((id) => [id, { statistics: { viewCount: "10" }, status: { privacyStatus: "public" } }]));
  const d = buildPerformance(history, yt, ["11:50", "16:50"], Date.UTC(2026, 11, 12, 12));
  assert.deepEqual(d.groups.theme, [{ name: "gold", count: 2, avg: 210 }]);
  assert.deepEqual(d.groups.hour.map((x) => x.name), ["16:50", "11:50"]);
  assert.equal(d.totals.videos, 3);
  assert.equal(d.videos[0].young, true);
  assert.equal(slotOf(stampDate("2026-12-10_100000"), ["11:50"]), "13:00");
});

test("YouTube blocks become warnings", () => {
  assert.equal(youtubeWarning({ status: { privacyStatus: "public" } }), null);
  assert.match(youtubeWarning({ contentDetails: { regionRestriction: { blocked: ["DE", "US"] } } }), /2 ülkede/);
  assert.match(youtubeWarning({ status: { uploadStatus: "rejected", rejectionReason: "copyright" } }), /telif/);
  assert.match(youtubeWarning(undefined), /bulunamadı/);
});

test("video ranges", () => {
  assert.deepEqual(parseRange("bytes=0-1", 100), [0, 1]);
  assert.deepEqual(parseRange("bytes=-10", 100), [90, 99]);
  assert.deepEqual(parseRange("bytes=50-", 100), [50, 99]);
  assert.equal(parseRange("bytes=200-", 100), null);
  assert.equal(parseRange(null, 100), null);
});

test("the panel script parses and every tab has a section", () => {
  const script = PANEL_HTML.match(/<script>([\s\S]*)<\/script>/)[1];
  new Function(script);
  for (const [, tab] of PANEL_HTML.matchAll(/data-tab="(\w+)"/g)) assert.ok(PANEL_HTML.includes(`<section id="${tab}"`), tab);
});

test("a finished preview stays pending until its own clip is visible", () => {
  const run = { status: "completed", conclusion: "success", created_at: "2026-12-12T09:19:36Z", updated_at: "2026-12-12T09:21:10Z" };
  const now = Date.parse("2026-12-12T09:21:20Z");
  assert.equal(previewPending(null, run, now), true);
  assert.equal(previewPending({ id: "2026-12-12_080000" }, run, now), true);
  assert.equal(previewPending({ id: "2026-12-12_092015" }, run, now), false);
  assert.equal(previewPending(null, run, now + 600e3), false);
  assert.equal(previewPending(null, { ...run, conclusion: "failure" }, now), false);
  assert.equal(previewPending(null, { ...run, status: "queued" }, now), true);
});

test("panel script is valid and knows damaged songs", () => {
  const code = [...PANEL_HTML.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]).join("\n");
  assert.doesNotThrow(() => new Function(code));
  assert.ok(code.includes("DAMAGED.has("));
});
