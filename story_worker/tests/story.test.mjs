// run from story_worker/:  node --test "tests/*.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";
import { aiBotApi, WRITERS } from "../src/ai.js";
import { PANEL_HTML } from "../src/panel.js";
import { serveCover, storyBotApi, storyPanelApi } from "../src/story.js";
import { socialPanelApi } from "../../worker/src/social.js";
import { countVotes, resultOf, voteOf } from "../src/votes.js";

const C = ["KAL", "KOŞ"];

test("reads votes the way people write them", () => {
  for (const t of ["KAL", "kal", "kalsın", "KALLLL!!", "bence kal"]) assert.equal(voteOf(t, C), "KAL", t);
  for (const t of ["KOŞ", "koş", "kos", "Koşşş 🔥", "koşsun", "kalma", "kalmasın"]) assert.equal(voteOf(t, C), "KOŞ", t);
  for (const t of ["çok iyi", "", "kalabalık", "kalp krizi geçirdim", "devamı ne zaman"]) assert.equal(voteOf(t, C), null, t);
  assert.equal(voteOf("SİL", ["SİL", "AÇ"]), "SİL");
});

test("one vote per person, the first one counts", () => {
  const votes = countVotes([{ user: "a", text: "koş", at: "2" }, { user: "a", text: "kal", at: "1" },
    { user: "b", text: "koş", at: "3" }, { user: "c", text: "süper", at: "4" }], C);
  assert.deepEqual(votes, { KAL: 1, KOŞ: 1 });
  assert.deepEqual(resultOf({ KAL: 3, KOŞ: 1 }, "KAL"), { winner: "KAL", votes: { KAL: 3, KOŞ: 1 }, total: 4, percent: 75, byAudience: true });
  assert.equal(resultOf({ KAL: 3, KOŞ: 1 }, "KOŞ").byAudience, false);       // never claim a vote that didn't happen
  assert.equal(resultOf({ KAL: 0, KOŞ: 0 }, "KOŞ").byAudience, false);
});

const IG = { token: "T", username: "me", userId: "9" }, EP = { id: "s01e01", n: 1, title: "Adres", choices: C };
const LIVE = { ...EP, status: "published", media_id: "77777" };
function fakeEnv(seed = {}) {
  const store = new Map(Object.entries({ "auth:ig": IG, "auth:elevenlabs_key": "k", ...seed }).map(([k, v]) => [k, typeof v === "string" ? v : JSON.stringify(v)]));
  const KV = { get: async (k, t) => { const v = store.get(k); return v === undefined ? null : t === "json" ? JSON.parse(v) : v; },
    put: async (k, v) => void store.set(k, v), delete: async (k) => void store.delete(k) };
  return { store, KV, GITHUB_TOKEN: "t", GITHUB_REPO: "o/r", WORKFLOW_FILE: "story.yml" };
}
async function withFetch(reply, work) {
  const calls = [], real = globalThis.fetch;
  globalThis.fetch = async (u, init) => { calls.push([String(u), init]); return reply(String(u)); };
  try { await work(() => calls.filter(([u]) => u.includes("dispatches")).map(([, i]) => JSON.parse(i.body).inputs)); } finally { globalThis.fetch = real; }
}
const req = (body, method = "POST") => new Request("https://x/", { method, body: JSON.stringify(body) });
const url = (id = "") => new URL("https://x/?id=" + id);
const bot = (env, what, body, id = "s01e01") => storyBotApi("story/" + what, body ? req(body, "PUT") : new Request("https://x/"), env, url(id));
const panel = (env, what, body) => storyPanelApi("story/" + what, req(body), env);
const idle = (env) => env.KV.delete("story:status");

test("a finished video is never posted until Paylaş is pressed", async () => {
  const env = fakeEnv();
  await withFetch(() => new Response(null, { status: 204 }), async (runs) => {
    assert.equal((await bot(env, "episode", { ...EP, episode: { lines: [] } })).status, 200);
    assert.deepEqual(runs(), []);
    assert.equal((await panel(env, "make", { choice: "KAL" })).status, 409);          // one video at a time
    assert.equal((await panel(env, "share", { id: "s01e09" })).status, 409);
    assert.deepEqual(runs(), []);
    assert.equal((await panel(env, "share", { id: "s01e01" })).status, 200);
    assert.deepEqual(runs(), [{ mode: "publish", id: "s01e01" }]);
    assert.equal((await panel(env, "share", { id: "s01e01" })).status, 409);          // double tap
    await bot(env, "published", { media_id: "77777" });
    await idle(env);
    assert.equal((await panel(env, "share", { id: "s01e01" })).status, 409);          // already live
    assert.equal((await bot(env, "episode", { ...EP, episode: {} })).status, 409);
  });
});

test("the owner sees the votes and the next episode follows the picked decision", async () => {
  const env = fakeEnv({ "story:index": [LIVE] });
  const data = { data: [{ id: "1", username: "me", text: "KAL", timestamp: "1" }, { id: "2", username: "a", text: "koş", timestamp: "2" }] };
  await withFetch((u) => (u.includes("dispatches") ? new Response(null, { status: 204 }) : Response.json(data)), async (runs) => {
    const seen = await (await storyPanelApi("story", new Request("https://x/"), env)).json();
    assert.deepEqual(seen.votes, { KAL: 0, KOŞ: 1 });
    assert.deepEqual(seen.comments, [{ user: "a", place: "Instagram", text: "koş", vote: "KOŞ" }]);
    assert.equal((await panel(env, "make", { choice: "UÇ" })).status, 409);
    assert.equal((await panel(env, "make", { choice: "KAL" })).status, 200);          // the owner may overrule
    assert.deepEqual(runs(), [{ mode: "make" }]);
    const { result } = await (await bot(env, "context")).json();
    assert.deepEqual([result.winner, result.byAudience], ["KAL", false]);
    assert.equal((await panel(env, "make", { choice: "KAL" })).status, 409);          // busy
  });
});

const YT = { clientId: "c", clientSecret: "s", refresh: "r", channelId: "UCme", channel: "Karar Hattı" };
const tube = (user, text, channel, at) => ({ id: user + at, snippet: { topLevelComment: { snippet: { authorDisplayName: user, authorChannelId: { value: channel }, textDisplay: text, publishedAt: at } } } });

test("votes of Instagram and YouTube are added up", async () => {
  const env = fakeEnv({ "auth:yt": YT, "story:index": [{ ...LIVE, youtube_id: "abcdefghijk" }] });
  let instagramDown = false;
  const reply = (u) => {
    if (u.includes("oauth2")) return Response.json({ access_token: "t" });
    if (u.includes("commentThreads")) return Response.json({ items: [tube("a", "KOŞ", "UCa", "3"), tube("b", "kal", "UCb", "4"), tube("Karar Hattı", "KAL ya da KOŞ?", "UCme", "1")] });
    return instagramDown ? Response.json({ error: { message: "kapalı" } }, { status: 400 }) : Response.json({ data: [{ id: "2", username: "a", text: "koş", timestamp: "2" }] });
  };
  await withFetch(reply, async () => {
    const look = async () => (await storyPanelApi("story", new Request("https://x/"), env)).json();
    const all = await look();
    assert.deepEqual([all.votes, all.voteWarning, all.missing], [{ KAL: 1, KOŞ: 2 }, null, []]);   // "a" may be two people
    instagramDown = true;
    const half = await look();
    assert.deepEqual([half.votes, half.voteWarning], [{ KAL: 1, KOŞ: 1 }, "Instagram: kapalı"]);
  });
});

test("an episode that is only on Instagram can be sent to YouTube later, once", async () => {
  const env = fakeEnv({ "auth:yt": YT, "story:index": [LIVE] });
  await withFetch(() => new Response(null, { status: 204 }), async (runs) => {
    assert.equal((await panel(env, "share", { id: "s01e01" })).status, 200);
    assert.deepEqual(runs(), [{ mode: "publish", id: "s01e01" }]);
    assert.equal((await bot(env, "published", { youtube_id: "kısa" })).status, 400);
    await bot(env, "published", { media_id: "77777", youtube_id: "abcdefghijk" });
    await idle(env);
    assert.equal((await panel(env, "share", { id: "s01e01" })).status, 409);
    const [ep] = JSON.parse(env.store.get("story:index"));
    assert.deepEqual([ep.media_id, ep.youtube_id], ["77777", "abcdefghijk"]);
  });
});

test("only the Karar Hattı channel can be connected", async () => {
  const env = { ...fakeEnv({ "auth:yt": { clientId: "c", clientSecret: "s" } }), YT_ONLY: "UCme" };
  let channel = "UCmusic";
  const back = () => socialPanelApi("oauth/youtube/callback", new Request("https://x/"), env, new URL("https://x/?code=1"));
  await withFetch((u) => Response.json(u.includes("channels") ? { items: [{ id: channel, snippet: { title: "K" } }] } : { access_token: "t", refresh_token: "r" }), async () => {
    assert.match(await (await back()).text(), /Yanlış kanal/);
    assert.equal(JSON.parse(env.store.get("auth:yt")).refresh, undefined);
    channel = "UCme";
    assert.match(await (await back()).text(), /YouTube bağlandı/);
    assert.equal(JSON.parse(env.store.get("auth:yt")).channelId, "UCme");
  });
});

test("without a voice key the owner uploads the recordings", async () => {
  const env = fakeEnv({ "auth:elevenlabs_key": "" });
  const upload = (who, bytes) => storyPanelApi("story/audio", new Request("https://x/", { method: "POST", body: bytes }), env, new URL("https://x/?id=s01e02&who=" + who));
  const mp3 = new Uint8Array(5000).fill(1); mp3.set([0x49, 0x44, 0x33]);
  await withFetch(() => new Response(null, { status: 204 }), async (runs) => {
    assert.equal((await (await bot(env, "context")).json()).voice, false);
    await bot(env, "episode", { ...EP, n: 2, status: "voice", scripts: [{ who: "n", voice: "Emin", text: "a" }, { who: "elif", voice: "Mochi", text: "b" }], episode: {} }, "s01e02");
    assert.equal((await panel(env, "share", { id: "s01e02" })).status, 409);          // no film yet
    assert.equal((await panel(env, "make", { choice: "KAL" })).status, 409);
    assert.equal((await upload("n", new Uint8Array(5000))).status, 409);              // not an MP3
    assert.equal((await upload("baska", mp3)).status, 409);
    assert.equal((await upload("n", mp3)).status, 200);
    assert.equal((await panel(env, "film", { id: "s01e02" })).status, 409);           // one is missing
    assert.equal((await upload("elif", mp3)).status, 200);
    assert.equal((await panel(env, "film", { id: "s01e02" })).status, 200);
    assert.deepEqual(runs(), [{ mode: "film", id: "s01e02" }]);
    const back = await storyBotApi("story/audio", new Request("https://x/"), env, new URL("https://x/?id=s01e02&who=elif"));
    assert.equal((await back.arrayBuffer()).byteLength, 5000);
    await idle(env);
    assert.equal((await panel(env, "delete", { id: "s01e02" })).status, 200);
    assert.deepEqual([...env.store.keys()].filter((k) => k.includes("s01e02")), []);
  });
});

test("the cover is served to Instagram", async () => {
  const env = fakeEnv();
  assert.equal((await serveCover(env, "s01e01")).status, 404);
  await storyBotApi("story/cover", new Request("https://x/", { method: "PUT", body: new Uint8Array(9) }), env, url("s01e01"));
  assert.equal((await serveCover(env, "s01e01")).headers.get("content-type"), "image/jpeg");
});

test("the next writer is used when one fails", async () => {
  const tried = [];
  const env = { AI: { run: async (m) => { tried.push(m); if (tried.length === 1) throw new Error("dolu"); return { choices: [{ message: { content: "tamam" } }] }; } } };
  const r = await (await aiBotApi("ai/write", req({ messages: [] }), env)).json();
  assert.deepEqual([r.text, r.model], ["tamam", WRITERS[1]]);
});

test("the panel script is valid JavaScript", () => {
  new Function(PANEL_HTML.match(/<script>([\s\S]*)<\/script>/)[1]);
});
