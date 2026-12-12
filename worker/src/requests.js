// Song-request inbox: reads the comments under our own videos, lets the owner tie a
// comment to a song in the panel, and answers the commenter once that song is posted.
// A reply is only ever sent for a request the owner approved in the panel, with the
// text shown there. Each decision has its own KV key (req:<platform>:<comment id>) so
// the panel and GitHub Actions never overwrite each other.
import { IG_GRAPH, ytAccessToken } from "./social.js";

const YT_API = "https://www.googleapis.com/youtube/v3";
const PREFIX = "req:";
const KEEP_S = 120 * 86400;
const REPLY_MAX = 500;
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

/** Uploaded song whose name shares the most words with the comment, or null. */
export function matchSong(text, songs) {
  const said = new Set(words(text));
  let best = null, bestScore = 0;
  for (const song of songs) {
    const name = [...new Set(words(song.replace(/\.\w{2,4}$/, "")))];
    const hits = name.filter((w) => said.has(w)).length;
    if (hits < 2 && !(hits === 1 && name.length <= 2)) continue;
    const score = hits + hits / name.length;
    if (score > bestScore) { best = song; bestScore = score; }
  }
  return best;
}

export function parseYouTube(data, channelId) {
  return (data.items || []).map((t) => {
    const top = t.snippet?.topLevelComment, s = top?.snippet;
    if (!s || s.authorChannelId?.value === channelId) return null;
    const answered = (t.replies?.comments || []).some((r) => r.snippet?.authorChannelId?.value === channelId);
    return { platform: "youtube", id: top.id, user: s.authorDisplayName || "", text: s.textOriginal || s.textDisplay || "",
      at: s.publishedAt, media: s.videoId || t.snippet.videoId || "", answered };
  }).filter(Boolean);
}

export function parseInstagram(data, username) {
  return (data.data || []).flatMap((m) => (m.comments?.data || []).map((c) => {
    const user = c.username || c.from?.username || "";
    if (user && user === username) return null;
    const answered = (c.replies?.data || []).some((r) => (r.username || r.from?.username) === username);
    return { platform: "instagram", id: String(c.id), user, text: c.text || "", at: c.timestamp, media: m.permalink || "", answered };
  }).filter(Boolean));
}

export const fillReply = (template, part) =>
  String(template).replace(/\{part\}/gi, part ? `Part ${part}` : "the new video").slice(0, REPLY_MAX);

// ------------------------------------------------------------------ reading comments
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
    const data = await get(`commentThreads?part=snippet,replies&maxResults=100&order=time&allThreadsRelatedToChannelId=${channelId}`);
    return { comments: parseYouTube(data, channelId) };
  } catch (e) {
    return { comments: [], error: e.message };
  }
}

async function instagramComments(env) {
  const ig = await env.KV.get("auth:ig", "json");
  if (!ig?.token) return { comments: [], error: "bağlı değil" };
  const fields = "permalink,comments.limit(50){id,text,username,timestamp,replies{username}}";
  const r = await fetch(`${IG_GRAPH}/${ig.userId}/media?limit=20&fields=${encodeURIComponent(fields)}`,
    { headers: { authorization: `Bearer ${ig.token}` } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) return { comments: [], error: j.error?.message || `HTTP ${r.status}` };
  return { comments: parseInstagram(j, ig.username) };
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
  const open = keys.filter((k) => k.metadata?.status === "waiting" || k.metadata?.status === "failed");
  return (await Promise.all(open.map((k) => env.KV.get(k.name, "json")))).filter(Boolean);
}

async function inbox(env, songs) {
  const [yt, ig, keys] = await Promise.all([
    youtubeComments(env),
    instagramComments(env).catch((e) => ({ comments: [], error: e.message })),
    storedKeys(env),
  ]);
  const decided = new Set(keys.map((k) => k.name));
  const comments = [...yt.comments, ...ig.comments]
    .filter((c) => !c.answered && !decided.has(keyOf(c)))
    .map((c) => ({ ...c, song: matchSong(c.text, songs) }))
    .map((c) => ({ ...c, likely: Boolean(c.song) || looksLikeRequest(c.text) }))
    .sort((a, b) => Number(b.likely) - Number(a.likely) || String(b.at).localeCompare(String(a.at)));
  return { comments, open: await openRequests(env, keys), errors: { youtube: yt.error, instagram: ig.error } };
}

// ------------------------------------------------------------------ answering
async function postReply(env, rec, message) {
  if (rec.platform === "youtube") {
    const { token, error } = await ytAccessToken(env);
    if (!token) return error || "YouTube bağlı değil";
    const r = await fetch(`${YT_API}/comments?part=snippet`, {
      method: "POST", headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify({ snippet: { parentId: rec.id, textOriginal: message } }),
    });
    return r.ok ? null : (await r.json().catch(() => ({}))).error?.message || `HTTP ${r.status}`;
  }
  const ig = await env.KV.get("auth:ig", "json");
  if (!ig?.token) return "Instagram bağlı değil";
  const r = await fetch(`${IG_GRAPH}/${rec.id}/replies`, {
    method: "POST", body: new URLSearchParams({ message, access_token: ig.token }),
  });
  return r.ok ? null : (await r.json().catch(() => ({}))).error?.message || `HTTP ${r.status}`;
}

async function answer(env, rec, part) {
  const error = await postReply(env, rec, fillReply(rec.reply, part)).catch((e) => e.message);
  const next = { ...rec, part, status: error ? "failed" : "done", error: error || undefined };
  await save(env, next);
  return next;
}

/** GitHub Actions: `track` was just posted as "Part N" on `platforms`. */
async function answerForTrack(env, { track, part, platforms }) {
  const open = await openRequests(env, await storedKeys(env));
  const mine = open.filter((r) => r.status === "waiting" && r.song.toLowerCase() === String(track || "").toLowerCase());
  const results = [];
  for (const rec of mine) {
    const posted = (platforms || []).includes(rec.platform);
    const next = posted ? await answer(env, rec, part)
      : { ...rec, part, status: "failed", error: "video bu platformda paylaşılamadı" };
    if (!posted) await save(env, next);
    results.push({ platform: rec.platform, status: next.status, error: next.error });
  }
  return results;
}

// ------------------------------------------------------------------ routes
export async function requestsPanelApi(path, request, env, songNames) {
  if (path === "requests" && request.method === "GET") return json(await inbox(env, await songNames()));
  if (path !== "requests" || request.method !== "POST") return null;
  const b = await request.json().catch(() => ({}));
  if (!ID_RULE[b.platform]?.test(String(b.id || ""))) return json({ error: "Yorum bulunamadı" }, 400);
  const base = { platform: b.platform, id: String(b.id), user: String(b.user || "").slice(0, 100), text: String(b.text || "").slice(0, 500) };
  if (b.action === "skip") {
    await save(env, { ...base, status: "skipped" });
    return json({ ok: true });
  }
  if (b.action === "cancel") {
    await env.KV.delete(keyOf(base));
    return json({ ok: true });
  }
  if (b.action === "approve") {
    const song = String(b.song || "").trim(), reply = String(b.reply || "").trim();
    if (!song || song.length > 200) return json({ error: "Şarkı seç" }, 400);
    if (!reply || reply.length > REPLY_MAX) return json({ error: `Cevap 1-${REPLY_MAX} karakter olmalı` }, 400);
    await save(env, { ...base, song, reply, status: "waiting" });
    return json({ ok: true });
  }
  if (b.action === "retry") {
    const rec = await env.KV.get(keyOf(base), "json");
    if (rec?.status !== "failed") return json({ error: "Tekrar denenecek cevap yok" }, 400);
    const next = await answer(env, rec, rec.part);
    return next.error ? json({ error: next.error }, 502) : json({ ok: true });
  }
  return json({ error: "action?" }, 400);
}

export async function requestsBotApi(action, request, env) {
  if (action !== "requests-answer" || request.method !== "POST") return null;
  return json({ results: await answerForTrack(env, await request.json()) });
}
