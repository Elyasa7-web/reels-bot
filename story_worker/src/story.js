// The story's memory. Nothing here runs by itself: every step is a button in the panel.
//   1. the owner reads the votes and picks the decision  → Actions writes the next episode
//   2. no ElevenLabs key: the owner uploads the recordings → Actions makes the film
//   3. the owner watches it and presses "Paylaş"          → Actions posts it
// KV: story:index  [{id, n, title, choices, status, asset, media_id, youtube_id, result, ...}] newest last
//     story:audio:<id>:<who> uploaded recording, story:cover:<id> jpeg
//     story:ep:<id> full episode, story:season the season's plan, story:status {text, error, busy, at}
import { github, githubToken, json } from "../../worker/src/core.js";
import { voiceKey } from "./ai.js";
import { readComments } from "./comments.js";
import { countVotes, resultOf, voteOf } from "./votes.js";

const MAX_JSON = 1_000_000, IN_CONTEXT = 12, SHOWN_COMMENTS = 40;
const BUSY_MS = 3 * 3600e3;                         // a run that says nothing for 3 h is dead
const MAX_AUDIO = 15e6, MAX_COVER = 8e6;
const WAITING = ["voice", "ready"];                // not posted yet
const WHO = /^[a-zçğıöşü]{1,20}$/;
export const ID = /^s\d{2}e\d{2,3}$/, CAST_ID = /^s\d{2}-[a-z]{1,20}$/;

const get = async (env, key, fallback) => (await env.KV.get(key, "json")) ?? fallback;
const put = (env, key, value) => env.KV.put(key, JSON.stringify(value));
const getIndex = (env) => get(env, "story:index", []);
const lastPublished = (index) => [...index].reverse().find((e) => e.status === "published");
/** The connected places, in the order they are posted to: ["instagram", "youtube"]. */
async function connected(env) {
  const [ig, yt] = await Promise.all([env.KV.get("auth:ig", "json"), env.KV.get("auth:yt", "json")]);
  return [ig?.token && "instagram", yt?.refresh && "youtube"].filter(Boolean);
}
const POSTED = { instagram: "media_id", youtube: "youtube_id" };
const missing = (ep, places) => places.filter((p) => !ep[POSTED[p]]);
const setStatus = (env, text, { error = false, busy = false } = {}) =>
  put(env, "story:status", { text, error, busy, at: new Date().toISOString() });

async function patch(env, id, changes) {
  const index = await getIndex(env);
  if (!index.some((e) => e.id === id)) return false;
  await put(env, "story:index", index.map((e) => (e.id === id ? { ...e, ...changes } : e)));
  return true;
}

// ------------------------------------------------------------------ votes
async function poll(env, ep) {
  const { comments, errors, all } = await readComments(env, ep);
  if (errors.length && errors.length === all) throw new Error(errors.join(" · "));
  return { voteWarning: errors.join(" · ") || null, votes: countVotes(comments, ep.choices), comments: [...comments]
    .sort((a, b) => String(b.at).localeCompare(String(a.at))).slice(0, SHOWN_COMMENTS)
    .map((c) => ({ user: c.user, place: c.place, text: c.text.slice(0, 200), vote: voteOf(c.text, ep.choices) })) };
}

// ------------------------------------------------------------------ starting a run
async function start(env, inputs, text) {
  if (!(await githubToken(env))) return { error: "GitHub bağlantısı yok" };
  const res = await github(env, `/actions/workflows/${env.WORKFLOW_FILE}/dispatches`, {
    method: "POST", body: JSON.stringify({ ref: "main", inputs }),
  });
  if (!res.ok) return { error: `GitHub: ${res.status}` };
  await setStatus(env, text, { busy: true });
  return { ok: true };
}

async function isBusy(env) {
  const s = await get(env, "story:status", {});
  return Boolean(s.busy) && Date.now() - Date.parse(s.at) < BUSY_MS;
}

/** "Bu kararla devam et": keeps the decision and orders the next episode. */
async function makeNext(env, choice) {
  const index = await getIndex(env), last = lastPublished(index);
  if (await isBusy(env)) return { error: "Bot şu an çalışıyor, bitmesini bekle." };
  if (index.some((e) => WAITING.includes(e.status))) return { error: "Önce bekleyen bölümü bitir ya da sil." };
  if (!last) return start(env, { mode: "make" }, "1. bölüm hazırlanıyor…");
  if (!last.choices.includes(choice)) return { error: "Önce kararı seç." };
  const votes = await countVotesSafely(env, last);
  await patch(env, last.id, { result: resultOf(votes, choice) });
  return start(env, { mode: "make" }, `Karar: ${choice}. ${last.n + 1}. bölüm hazırlanıyor…`);
}

// the owner may decide by eye even when Instagram doesn't answer
const countVotesSafely = (env, ep) => poll(env, ep).then((p) => p.votes)
  .catch(() => Object.fromEntries(ep.choices.map((c) => [c, 0])));

async function share(env, id) {
  const ep = (await getIndex(env)).find((e) => e.id === id);
  if (!["ready", "published"].includes(ep?.status)) return { error: "Paylaşılacak bölüm bulunamadı." };
  if (await isBusy(env)) return { error: "Bot şu an çalışıyor, bitmesini bekle." };
  const places = await connected(env);
  if (!places.length) return { error: "Önce Instagram ya da YouTube hesabını bağla." };
  if (!missing(ep, places).length) return { error: "Bu bölüm zaten paylaşılmış." };
  return start(env, { mode: "publish", id }, `${ep.n}. bölüm paylaşılıyor…`);
}

// ------------------------------------------------------------------ recordings made by the owner
const audioKey = (id, who) => `story:audio:${id}:${who}`;

async function saveAudio(request, env, url) {
  const id = url.searchParams.get("id") || "", who = url.searchParams.get("who") || "";
  const ep = (await getIndex(env)).find((e) => e.id === id);
  if (ep?.status !== "voice" || !ep.scripts.some((s) => s.who === who)) return { error: "Bu bölüm ses beklemiyor." };
  if (await isBusy(env)) return { error: "Bot şu an çalışıyor, bitmesini bekle." };
  const data = await request.arrayBuffer();
  if (data.byteLength < 2000 || data.byteLength > MAX_AUDIO) return { error: "Ses dosyası çok küçük ya da çok büyük." };
  const [a, b, c] = new Uint8Array(data);
  const isMp3 = (a === 0x49 && b === 0x44 && c === 0x33) || (a === 0xff && (b & 0xe0) === 0xe0);
  if (!isMp3) return { error: "Bu bir MP3 dosyası değil. ElevenLabs'ten MP3 olarak indir." };
  await env.KV.put(audioKey(id, who), data);
  await patch(env, id, { scripts: ep.scripts.map((s) => (s.who === who ? { ...s, uploaded: true } : s)) });
  return { ok: true };
}

async function makeFilm(env, id) {
  const ep = (await getIndex(env)).find((e) => e.id === id);
  if (ep?.status !== "voice") return { error: "Bu bölüm ses beklemiyor." };
  if (!ep.scripts.every((s) => s.uploaded)) return { error: "Önce bütün sesleri yükle." };
  if (await isBusy(env)) return { error: "Bot şu an çalışıyor, bitmesini bekle." };
  return start(env, { mode: "film", id }, `${ep.n}. bölümün videosu hazırlanıyor…`);
}

async function remove(env, id) {
  const index = await getIndex(env), ep = index.find((e) => e.id === id);
  if (!WAITING.includes(ep?.status)) return { error: "Sadece paylaşılmamış bölüm silinebilir." };
  if (await isBusy(env)) return { error: "Bot şu an çalışıyor, bitmesini bekle." };
  await put(env, "story:index", index.filter((e) => e.id !== id));
  const files = [`story:ep:${id}`, `story:cover:${id}`, ...(ep.scripts || []).map((s) => audioKey(id, s.who))];
  await Promise.all(files.map((k) => env.KV.delete(k)));
  await setStatus(env, `${ep.n}. bölüm silindi. Kararı tekrar seçip yenisini hazırlatabilirsin.`);
  return { ok: true };
}

// ------------------------------------------------------------------ GitHub Actions side
async function castPicture(request, env, id) {
  const key = `story:cast:${id}`;
  if (request.method === "PUT") {
    await env.KV.put(key, await request.arrayBuffer());
    return json({ ok: true });
  }
  const img = await env.KV.get(key, "arrayBuffer");
  return img ? new Response(img, { headers: { "content-type": "image/jpeg" } }) : json({ error: "not found" }, 404);
}

/** Public: Instagram fetches the cover here. */
export async function serveCover(env, id) {
  const img = await env.KV.get(`story:cover:${id}`, "arrayBuffer");
  return img ? new Response(img, { headers: { "content-type": "image/jpeg", "cache-control": "no-cache" } }) : new Response("Not found", { status: 404 });
}

async function saveCover(request, env, id) {
  const data = await request.arrayBuffer();
  if (!data.byteLength || data.byteLength > MAX_COVER) return json({ error: "cover size" }, 400);
  await env.KV.put(`story:cover:${id}`, data);
  return json({ ok: true });
}

async function sendAudio(env, id, who) {
  const data = await env.KV.get(audioKey(id, who), "arrayBuffer");
  return data ? new Response(data, { headers: { "content-type": "audio/mpeg" } }) : json({ error: "not found" }, 404);
}

export async function storyBotApi(action, request, env, url) {
  if (!action.startsWith("story/")) return null;
  const what = action.slice("story/".length), id = url.searchParams.get("id") || "";
  if (what === "cast" && CAST_ID.test(id)) return castPicture(request, env, id);
  const who = url.searchParams.get("who") || "";
  if (what === "audio" && request.method === "GET" && ID.test(id) && WHO.test(who)) return sendAudio(env, id, who);
  if (what === "cover" && request.method === "PUT" && ID.test(id)) return saveCover(request, env, id);
  const index = await getIndex(env);
  if (request.method === "GET") {
    if (what === "context") {
      const last = lastPublished(index);
      return json({ season: await get(env, "story:season", null), last: last || null, result: last?.result || null,
        voice: Boolean(await voiceKey(env)),
        episodes: index.filter((e) => e.status === "published").slice(-IN_CONTEXT) });
    }
    const meta = index.find((e) => e.id === id);
    return what === "episode" && meta ? json({ ...meta, episode: await get(env, `story:ep:${id}`, null) }) : json({ error: "not found" }, 404);
  }
  if (request.method !== "PUT") return null;
  const text = await request.text();
  if (text.length > MAX_JSON) return json({ error: "too big" }, 400);
  const body = JSON.parse(text);
  if (what === "status") await setStatus(env, String(body.text || "").slice(0, 600), { error: Boolean(body.error), busy: Boolean(body.busy) });
  else if (what === "season") await put(env, "story:season", body);
  else if (what === "episode" && ID.test(id)) {
    if (index.find((e) => e.id === id)?.status === "published") return json({ error: "already published" }, 409);
    const { episode, ...meta } = body;
    await put(env, `story:ep:${id}`, episode);
    await put(env, "story:index", [...index.filter((e) => e.id !== id), { ...meta, id, status: meta.status === "voice" ? "voice" : "ready", created: new Date().toISOString() }]);
  } else if (what === "published" && ID.test(id) && (body.media_id || body.youtube_id)) {
    if ((body.media_id && !/^\d{5,30}$/.test(body.media_id)) || (body.youtube_id && !/^[\w-]{11}$/.test(body.youtube_id))) return json({ error: "id?" }, 400);
    const posted = Object.fromEntries(Object.values(POSTED).filter((k) => body[k]).map((k) => [k, body[k]]));
    const published = index.find((e) => e.id === id)?.published || new Date().toISOString();
    if (!(await patch(env, id, { status: "published", ...posted, published }))) return json({ error: "not found" }, 404);
  } else return json({ error: "unknown" }, 404);
  return json({ ok: true });
}

// ------------------------------------------------------------------ panel side
async function overview(env) {
  const index = await getIndex(env), last = lastPublished(index), season = await get(env, "story:season", null);
  const places = await connected(env);
  const asked = last ? await poll(env, last).catch((e) => ({ voteError: e.message })) : {};
  return { ...asked, last: last || null, places, missing: last ? missing(last, places) : [], ready: index.find((e) => e.status === "ready") || null,
    toRecord: index.find((e) => e.status === "voice") || null, busy: await isBusy(env),
    status: await get(env, "story:status", null), episodes: [...index].reverse().slice(0, 40),
    season: season && { n: season.n, title: season.title } };
}

export async function storyPanelApi(path, request, env, url) {
  if (path === "story" && request.method === "GET") return json(await overview(env));
  if (path === "story/audio" && request.method === "POST") {
    const r = await saveAudio(request, env, url);
    return json(r, r.error ? 409 : 200);
  }
  const work = { "story/film": (b) => makeFilm(env, b.id), "story/make": (b) => makeNext(env, b.choice), "story/share": (b) => share(env, b.id), "story/delete": (b) => remove(env, b.id) }[path];
  if (!work || request.method !== "POST") return null;
  const r = await work(await request.json().catch(() => ({})));
  return json(r, r.error ? 409 : 200);
}
