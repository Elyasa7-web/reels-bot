// Song-request inbox: reads the comments under our own videos, lets the owner tie a
// comment to a song in the panel, and tells the commenter in which Part it will come.
// A reply is only ever sent when the owner presses approve in the panel, with the
// text shown there. Each decision has its own KV key (req:<platform>:<comment id>) so
// the panel and GitHub Actions never overwrite each other.
import { IG_GRAPH, ytAccessToken } from "./social.js";

const YT_API = "https://www.googleapis.com/youtube/v3";
const PREFIX = "req:";
const KEEP_S = 730 * 86400;             // older comments are read too, so decisions must outlive them
const YT_PAGES = 6, YT_REPLY_FETCHES = 15, IG_PAGES = 6, IG_COMMENT_PAGES = 10;   // a Worker request may make 50 calls
const HANDLED_MAX = 150;
const REPLY_MAX = 500, MANUAL_MAX = 450;       // room for the "@name " in front of an answer to a reply
const ID_RULE = { youtube: /^[\w.-]{10,100}$/, instagram: /^\d{5,30}$/ };
const FILLER = new Set(["the", "and", "official", "video", "music", "audio", "lyric", "lyrics", "feat", "remix",
  "song", "please", "you", "this", "with", "for", "can", "version", "live", "mp3"]);

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

// ------------------------------------------------------------------ pure helpers (tests/)
const words = (text) => (String(text || "").toLowerCase().match(/[\p{L}\p{N}]+/gu) || [])
  .filter((w) => w.length > 2 && !FILLER.has(w));

/** Rough guess, only used for sorting: everything is still shown in the panel. */
export function looksLikeRequest(text) {
  const t = String(text || "").toLowerCase();
  if (/(what|which)('s| is)?.{0,15}(song|music)|(song|music) name|name of|şarkının adı|şarkı ne/.test(t)) return false;
  return /\b(do|make|use|play|try|add|request|song|next|pls|plz|please|can you|could you|by)\b|şarkı|yapar|yapsana|yap\b|istek|müzik|ekle|sıradaki| [-–—] /.test(t);
}

/** Songs with their words split once: splitting them again for every comment costs too much CPU. */
export const indexSongs = (songs) =>
  songs.map((song) => ({ song, name: [...new Set(words(song.replace(/\.\w{2,4}$/, "")))] }));

/** Uploaded song whose name shares the most words with the comment, or null. */
export function matchSong(text, songs) {
  const index = typeof songs[0] === "string" ? indexSongs(songs) : songs;
  const said = new Set(words(text));
  let best = null, bestScore = 0;
  for (const { song, name } of index) {
    const hits = name.filter((w) => said.has(w)).length;
    if (hits < 2 && !(hits === 1 && name.length <= 2)) continue;
    const score = hits + hits / name.length;
    if (score > bestScore) { best = song; bestScore = score; }
  }
  return best;
}

const bare = (name) => String(name || "").replace(/^@/, "").toLowerCase();

/** Is our reply `text` meant for `user`? Without a leading @name it is for whoever wrote before it.
 *  The name may run into the next word ("@annhaha"), so its start is compared. */
function meantFor(text, user) {
  const name = (text.match(/^[\s\u200b]*@([^\s@]+)/) || [])[1];
  return !name || (Boolean(bare(user)) && name.toLowerCase().startsWith(bare(user)));
}

/** Viewers' comments of one thread: the top comment and every reply below it, also below our
 *  own question. Answered = we wrote to that person later. `talk` = that person wrote again
 *  after our answer ("thanks!"), which the panel lists apart from new comments. */
function threadComments(top, replies) {
  const ours = replies.filter((r) => r.own);
  const items = replies.filter((r) => !r.own).map((r) => {
    const toThem = ours.filter((o) => meantFor(o.text, r.user));
    const answered = toThem.some((o) => String(o.at) >= String(r.at));
    const before = toThem.some((o) => /^[\s\u200b]*@/.test(o.text) || bare(r.user) === bare(top.user));
    return { ...r, parent: top.id, parentUser: top.own ? "" : top.user, answered, ...(!answered && before ? { talk: true } : {}) };
  });
  return (top.own ? items : [{ ...top, answered: ours.length > 0 }, ...items]).map(({ own, ...c }) => c);
}

export function parseYouTube(data, channelId, held = false) {
  return (data.items || []).flatMap((t) => {
    const top = t.snippet?.topLevelComment;
    if (!top?.snippet) return [];
    const media = top.snippet.videoId || t.snippet.videoId || "";
    const one = ({ id, snippet: s }) => ({ platform: "youtube", id, user: s.authorDisplayName || "",
      text: s.textOriginal || s.textDisplay || "", at: s.publishedAt, media, own: s.authorChannelId?.value === channelId,
      ...(held ? { held } : {}) });
    return threadComments(one(top), (t.replies?.comments || []).filter((r) => r.snippet).map(one));
  });
}

export function parseInstagram(data, username) {
  return (data.data || []).flatMap((m) => (m.comments?.data || []).flatMap((c) => {
    const one = (x) => {
      const user = x.username || x.from?.username || "";
      return { platform: "instagram", id: String(x.id), user, text: x.text || "", at: x.timestamp, media: m.permalink || "", own: Boolean(user) && user === username };
    };
    return threadComments(one(c), (c.replies?.data || []).map(one));
  }));
}

export const fillReply = (template, part) =>
  String(template).replace(/\{part\}/gi, `Part ${part}`).slice(0, REPLY_MAX);

/** Number of the last posted video of the series (the next one is +1). */
export const lastPart = (history) => Math.max(0, ...(history || []).map((h) => Number(h.episode) || 0));

// ------------------------------------------------------------------ reading comments
/** Every thread of the channel, page by page. A thread carries only a few of its replies, so the
 *  rest of a longer one is read separately. What was read so far is kept when a later page fails. */
async function youtubeThreads(get, channelId) {
  const items = [];
  let error, page = "";
  for (let i = 0; i < YT_PAGES; i++) {
    try {
      const data = await get(`commentThreads?part=snippet,replies&maxResults=100&order=time&textFormat=plainText&allThreadsRelatedToChannelId=${channelId}${page}`);
      items.push(...(data.items || []));
      if (!data.nextPageToken) break;
      page = `&pageToken=${encodeURIComponent(data.nextPageToken)}`;
    } catch (e) { error = e.message; break; }
  }
  const short = items.filter((t) => (t.snippet?.totalReplyCount || 0) > (t.replies?.comments || []).length).slice(0, YT_REPLY_FETCHES);
  const full = new Map(await Promise.all(short.map(async (t) => {
    const data = await get(`comments?part=snippet&maxResults=100&textFormat=plainText&parentId=${encodeURIComponent(t.id)}`).catch(() => null);
    return [t.id, data?.items || t.replies?.comments || []];
  })));
  return { items: items.map((t) => (full.has(t.id) ? { ...t, replies: { comments: full.get(t.id) } } : t)), error };
}

async function youtubeComments(env) {
  const { token, error } = await ytAccessToken(env);
  if (!token) return { comments: [], error };
  const get = async (path) => {
    const r = await fetch(`${YT_API}/${path}`, { headers: { authorization: `Bearer ${token}` } });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error?.message || `HTTP ${r.status}`);
    return j;
  };
  try {
    const channelId = (await get("channels?part=id&mine=true")).items?.[0]?.id;
    if (!channelId) return { comments: [], error: "kanal bulunamadı" };
    const threads = await youtubeThreads(get, channelId);
    // comments YouTube is holding back are only visible to the owner; not being able to read them is no error
    const held = await Promise.all(["heldForReview", "likelySpam"].map((status) =>
      get(`commentThreads?part=snippet,replies&maxResults=100&textFormat=plainText&moderationStatus=${status}&allThreadsRelatedToChannelId=${channelId}`)
        .catch(() => ({ items: [] }))));
    return { comments: [...parseYouTube(threads, channelId), ...held.flatMap((d) => parseYouTube(d, channelId, true))], error: threads.error };
  } catch (e) {
    return { comments: [], error: e.message };
  }
}

async function instagramComments(env) {
  const ig = await env.KV.get("auth:ig", "json");
  if (!ig?.token) return { comments: [], error: "bağlı değil" };
  const get = async (url) => {
    const r = await fetch(url, { headers: { authorization: `Bearer ${ig.token}` } });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error?.message || `HTTP ${r.status}`);
    return j;
  };
  const one = "id,text,username,timestamp";
  const fields = `permalink,comments.limit(50){${one},replies.limit(50){${one}}}`;
  const media = [];
  let error, next = `${IG_GRAPH}/${ig.userId}/media?limit=25&fields=${encodeURIComponent(fields)}`;
  try {
    for (let i = 0; next && i < IG_PAGES; i++) {
      const page = await get(next);
      media.push(...(page.data || []));
      next = page.paging?.next;
    }
    const more = media.map((m) => ({ permalink: m.permalink, next: m.comments?.paging?.next })).filter((m) => m.next);
    for (let i = 0; more.length && i < IG_COMMENT_PAGES; i++) {
      const { permalink, next: url } = more.shift();
      const page = await get(url);
      media.push({ permalink, comments: page });
      if (page.paging?.next) more.push({ permalink, next: page.paging.next });
    }
  } catch (e) { error = e.message; }
  return { comments: parseInstagram({ data: media }, ig.username), error };
}

// ------------------------------------------------------------------ stored decisions
const keyOf = (r) => `${PREFIX}${r.platform}:${r.id}`;

const save = (env, rec) =>
  env.KV.put(keyOf(rec), JSON.stringify(rec), { expirationTtl: KEEP_S, metadata: { status: rec.status } });

async function storedKeys(env) {
  const keys = [];
  let cursor;
  do {
    const page = await env.KV.list({ prefix: PREFIX, cursor });
    keys.push(...page.keys);
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  return keys;
}

async function openRequests(env, keys) {
  const open = keys.filter((k) => k.metadata?.status === "failed");
  return (await Promise.all(open.map((k) => env.KV.get(k.name, "json")))).filter(Boolean);
}

async function inbox(env, songs) {
  const [yt, ig, keys, history] = await Promise.all([
    youtubeComments(env),
    instagramComments(env).catch((e) => ({ comments: [], error: e.message })),
    storedKeys(env),
    env.KV.get("state:history.json", "json"),
  ]);
  const decided = new Map(keys.map((k) => [k.name, k.metadata?.status]));
  const index = indexSongs(songs);
  const newest = (a, b) => String(b.at).localeCompare(String(a.at));
  const all = [...new Map([...yt.comments, ...ig.comments].map((c) => [keyOf(c), c])).values()].sort(newest);
  const isHandled = (c) => c.answered || decided.has(keyOf(c));
  const comments = all.filter((c) => !isHandled(c))
    .map((c) => ({ ...c, song: matchSong(c.text, index) }))
    .map((c) => ({ ...c, likely: Boolean(c.song) || looksLikeRequest(c.text) }))
    .sort((a, b) => Number(b.likely) - Number(a.likely));                 // stable: newest first inside
  const handled = all.filter((c) => isHandled(c) && decided.get(keyOf(c)) !== "failed")
    .map((c) => ({ ...c, skipped: !c.answered && decided.get(keyOf(c)) === "skipped" }));
  return { comments, handled: handled.slice(0, HANDLED_MAX), total: all.length, lastPart: lastPart(history),
    open: await openRequests(env, keys), errors: { youtube: yt.error, instagram: ig.error } };
}

// ------------------------------------------------------------------ answering
async function postReply(env, rec, message) {
  if (rec.platform === "youtube") {
    const { token, error } = await ytAccessToken(env);
    if (!token) return error || "YouTube bağlı değil";
    const r = await fetch(`${YT_API}/comments?part=snippet`, {
      method: "POST", headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify({ snippet: { parentId: rec.parent || rec.id, textOriginal: message } }),
    });
    return r.ok ? null : (await r.json().catch(() => ({}))).error?.message || `HTTP ${r.status}`;
  }
  const ig = await env.KV.get("auth:ig", "json");
  if (!ig?.token) return "Instagram bağlı değil";
  const r = await fetch(`${IG_GRAPH}/${rec.parent || rec.id}/replies`, {
    method: "POST", body: new URLSearchParams({ message, access_token: ig.token }),
  });
  return r.ok ? null : (await r.json().catch(() => ({}))).error?.message || `HTTP ${r.status}`;
}

/** An answer to a reply lands at the end of the thread, so it starts with that person's name. */
export const addressed = (rec, message) =>
  (rec.parent && rec.user ? `@${rec.user.replace(/^@/, "")} ${message}` : message).slice(0, REPLY_MAX);

async function answer(env, rec, part) {
  const text = part ? fillReply(rec.reply, part) : rec.reply;             // the owner's own words carry no Part
  const error = await postReply(env, rec, addressed(rec, text)).catch((e) => e.message);
  const next = { ...rec, part, status: error ? "failed" : "done", error: error || undefined };
  await save(env, next);
  return next;
}

// ------------------------------------------------------------------ routes
export async function requestsPanelApi(path, request, env, songNames) {
  if (path === "requests" && request.method === "GET") return json(await inbox(env, await songNames()));
  if (path !== "requests" || request.method !== "POST") return null;
  const b = await request.json().catch(() => ({}));
  if (!ID_RULE[b.platform]?.test(String(b.id || ""))) return json({ error: "Yorum bulunamadı" }, 400);
  if (b.parent && !ID_RULE[b.platform].test(String(b.parent))) return json({ error: "Yorum bulunamadı" }, 400);
  const base = { ...(b.parent ? { parent: String(b.parent) } : {}), platform: b.platform, id: String(b.id), user: String(b.user || "").slice(0, 100), text: String(b.text || "").slice(0, 500) };
  if (b.action === "skip") {
    await save(env, { ...base, status: "skipped" });
    return json({ ok: true });
  }
  if (b.action === "cancel") {
    await env.KV.delete(keyOf(base));
    return json({ ok: true });
  }
  if (b.action === "reply") {                                             // free answer: no song, the queue is not touched
    const reply = String(b.reply || "").trim();
    if (!reply || reply.length > MANUAL_MAX) return json({ error: `Cevap 1-${MANUAL_MAX} karakter olmalı` }, 400);
    if (/\{part\}/i.test(reply)) return json({ error: "{part} sadece şarkı onaylarken kullanılır" }, 400);
    if ((await env.KV.get(keyOf(base), "json"))?.status === "done") return json({ error: "Bu yorum zaten cevaplandı" }, 409);
    const next = await answer(env, { ...base, reply });
    return json({ ok: !next.error, error: next.error, status: next.status });
  }
  if (b.action === "approve") {
    const part = Number(b.part), song = String(b.song || "").trim(), reply = String(b.reply || "").trim();
    if (!song || song.length > 200) return json({ error: "Şarkı seç" }, 400);
    if (!reply || reply.length > REPLY_MAX) return json({ error: `Cevap 1-${REPLY_MAX} karakter olmalı` }, 400);
    if (!Number.isInteger(part) || part < 1 || part > 99999) return json({ error: "Part numarası hesaplanamadı" }, 400);
    if ((await env.KV.get(keyOf(base), "json"))?.status === "done") return json({ error: "Bu yorum zaten cevaplandı" }, 409);
    const next = await answer(env, { ...base, song, reply }, part);       // failed ones stay listed with "retry"
    return json({ ok: !next.error, error: next.error, status: next.status });
  }
  if (b.action === "retry") {
    const rec = await env.KV.get(keyOf(base), "json");
    if (rec?.status !== "failed") return json({ error: "Tekrar denenecek cevap yok" }, 400);
    const next = await answer(env, rec, rec.part);
    return next.error ? json({ error: next.error }, 502) : json({ ok: true });
  }
  return json({ error: "action?" }, 400);
}
