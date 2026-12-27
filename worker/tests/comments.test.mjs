// Every viewer comment must reach the panel: replies, later pages, long threads, held ones.
import assert from "node:assert/strict";
import { test } from "node:test";
import { addressed, parseInstagram, parseYouTube, requestsPanelApi } from "../src/requests.js";

const c = (id, who, at, text = "x") => ({ id, snippet: { authorChannelId: { value: who }, authorDisplayName: `@${who}`, textDisplay: text, publishedAt: at, videoId: "v" } });
const thread = (top, replies = [], total = replies.length) => ({ id: top.id, snippet: { topLevelComment: top, totalReplyCount: total }, replies: { comments: replies } });
const pick = (list) => list.map((x) => [x.id, x.answered]);

test("viewers' replies below our own question are shown", () => {
  const data = { items: [thread(c("q", "ME", "1"), [c("q.1", "ann", "2", "Coffee"), c("q.2", "bob", "3", "Ruby"), c("q.3", "ME", "4", "@ann Part 5")])] };
  const list = parseYouTube(data, "ME");
  assert.deepEqual(pick(list), [["q.1", true], ["q.2", false]]);          // answering ann must not hide bob
  assert.equal(list[1].parent, "q");
});

test("a viewer who writes again after our answer is shown again", () => {
  const data = { items: [thread(c("t", "ann", "1"), [c("t.1", "ME", "2", "ok"), c("t.2", "ann", "3", "and Ruby?"), c("t.3", "bob", "3", "me too")])] };
  assert.deepEqual(pick(parseYouTube(data, "ME")), [["t", true], ["t.2", false], ["t.3", false]]);
  assert.deepEqual(parseYouTube(data, "ME").map((x) => Boolean(x.talk)), [false, true, false]);   // bob is new
});

test("answers without a name, glued to the name or in the same second count", () => {
  const answered = (text, at = "3") => parseYouTube({ items: [thread(c("q", "ME", "1"), [c("q.1", "ann", "2", "Ruby"), c("q.2", "ME", at, text)])] }, "ME")[0].answered;
  assert.equal(answered("Ruby noted"), true);
  assert.equal(answered("\u00a0@ann\u00a0 added"), true);
  assert.equal(answered("@annhahaha"), true);
  assert.equal(answered("@ann added", "2"), true);
  assert.equal(answered("@bob added"), false);
  assert.equal(answered("@ann added", "1"), false);
});

test("instagram replies are read too", () => {
  const data = { data: [{ permalink: "p", comments: { data: [{ id: 1, username: "me", timestamp: "1", replies: { data: [{ id: 2, username: "fan", text: "Ruby", timestamp: "2" }] } }] } }] };
  assert.deepEqual(parseInstagram(data, "me").map((x) => [x.id, x.parent, x.answered]), [["2", "1", false]]);
});

test("an answer to a reply names the person", () => {
  assert.equal(addressed({ parent: "q", user: "@ann" }, "hi"), "@ann hi");
  assert.equal(addressed({ user: "@ann" }, "hi"), "hi");
});

function env(seed) {
  const store = new Map(Object.entries(seed)), meta = new Map();
  return { KV: {
    get: async (k, t) => { const v = store.get(k); return v === undefined ? null : t === "json" ? JSON.parse(v) : v; },
    put: async (k, v, o) => { store.set(k, v); meta.set(k, o?.metadata); },
    list: async ({ prefix }) => ({ list_complete: true, keys: [...store.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name, metadata: meta.get(name) })) }),
  } };
}
const AUTH = { "auth:yt": JSON.stringify({ refresh: "r", clientId: "c", clientSecret: "s" }), "auth:ig": JSON.stringify({ token: "t", userId: "9", username: "me" }) };

async function withFetch(handler, run) {
  const real = globalThis.fetch, urls = [];
  globalThis.fetch = async (url, init) => { urls.push(String(url)); return handler(new URL(String(url)), init); };
  try { return await run(urls); } finally { globalThis.fetch = real; }
}

function server(url) {
  const q = url.searchParams, at = "2026-12-20";
  if (url.pathname.endsWith("/channels")) return Response.json({ items: [{ id: "ME" }] });
  if (url.pathname.endsWith("/comments")) return Response.json({ items: Array.from({ length: 8 }, (_, i) => c(`long.${i}`, `u${i}`, at)) });
  if (url.pathname.endsWith("/commentThreads")) {
    if (q.get("moderationStatus") === "heldForReview") return Response.json({ items: [thread(c("held", "zed", at))] });
    if (q.get("moderationStatus")) return Response.json({ error: { message: "no" } }, { status: 400 });
    return q.get("pageToken") ? Response.json({ items: [thread(c("page2", "eve", at)), thread(c("long", "ME", at), [c("long.0", "u0", at)], 8)] })
      : Response.json({ items: [thread(c("page1", "dan", at))], nextPageToken: "n" });
  }
  if (url.hostname === "graph.facebook.com") {
    if (url.pathname === "/more") return Response.json({ data: [{ id: 12, username: "kim", text: "b" }] });
    if (url.pathname === "/older") return Response.json({ data: [{ permalink: "old", comments: { data: [{ id: 13, username: "lee", text: "c" }] } }] });
    return Response.json({ data: [{ permalink: "new", comments: { data: [{ id: 11, username: "joe", text: "a" }], paging: { next: "https://graph.facebook.com/more" } } }], paging: { next: "https://graph.facebook.com/older" } });
  }
  return Response.json({ access_token: "t" });
}

test("the inbox reads every page, long threads and held comments", () => withFetch(server, async (urls) => {
  const res = await (await requestsPanelApi("requests", new Request("https://x/"), env(AUTH), async () => ["A - B.mp3"])).json();
  const ids = res.comments.map((x) => x.id).sort();
  assert.deepEqual(ids, ["11", "12", "13", "held", "page1", "page2", ...Array.from({ length: 8 }, (_, i) => `long.${i}`)].sort());
  assert.equal(res.comments.find((x) => x.id === "held").held, true);
  assert.deepEqual(res.errors, {});
  assert.ok(urls.length < 50, "a Worker request may make 50 calls");
}));

test("a failing later page keeps what was read and says so", () => withFetch(
  (url) => url.searchParams.get("pageToken") ? Response.json({ error: { message: "quota" } }, { status: 403 }) : server(url),
  async () => {
    const res = await (await requestsPanelApi("requests", new Request("https://x/"), env(AUTH), async () => [])).json();
    assert.ok(res.comments.some((x) => x.id === "page1"));
    assert.equal(res.errors.youtube, "quota");
  }));

test("a reply is answered in its thread, with the name in front", () => withFetch(() => Response.json({ access_token: "t" }), async () => {
  let sent;
  const real = globalThis.fetch;
  globalThis.fetch = async (url, init) => { if (String(url).includes("/comments?")) sent = JSON.parse(init.body).snippet; return real(url, init); };
  const body = { action: "approve", platform: "youtube", id: "UgzABCDEFGHIJ.reply1", parent: "UgzABCDEFGHIJ", user: "@ann", song: "A.mp3", reply: "out in {part}", part: 7 };
  const post = (b) => requestsPanelApi("requests", new Request("https://x/", { method: "POST", body: JSON.stringify(b) }), env(AUTH));
  assert.equal((await post({ ...body, parent: "../x" })).status, 400);
  assert.equal((await post(body)).status, 200);
  assert.deepEqual(sent, { parentId: "UgzABCDEFGHIJ", textOriginal: "@ann out in Part 7" });
}));

test("the owner's own answer is sent as written, once, without a song", async () => {
  const e = env(AUTH), sent = [];
  let fail = true;
  const handler = (url, init) => {
    if (!url.pathname.endsWith("/comments")) return Response.json({ access_token: "t" });
    sent.push(JSON.parse(init.body).snippet);
    return fail ? Response.json({ error: { message: "busy" } }, { status: 500 }) : Response.json({ id: "1" });
  };
  const send = async (b) => { const r = await requestsPanelApi("requests", new Request("https://x/", { method: "POST", body: JSON.stringify({ platform: "youtube", id: "UgzABCDEFGHIJ", ...b }) }), e); return [r.status, await r.json()]; };
  await withFetch(handler, async () => {
    assert.equal((await send({ action: "reply", reply: " " }))[0], 400);
    assert.equal((await send({ action: "reply", reply: "out in {part}" }))[0], 400);
    assert.equal((await send({ action: "reply", reply: "x".repeat(451) }))[0], 400);
    assert.equal(sent.length, 0);
    assert.deepEqual((await send({ action: "reply", reply: "Thanks a lot!" }))[1], { ok: false, error: "busy", status: "failed" });
    fail = false;
    assert.equal((await send({ action: "retry" }))[1].ok, true);
    assert.equal((await send({ action: "reply", reply: "again" }))[0], 409);
    assert.deepEqual(sent, Array(2).fill({ parentId: "UgzABCDEFGHIJ", textOriginal: "Thanks a lot!" }));
  });
});
