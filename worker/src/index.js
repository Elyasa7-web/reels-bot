// Reels Bot backend on Cloudflare Workers (free plan, no card needed).
//  - Music, queue, cues, history → Workers KV
//  - Videos → GitHub Releases of the private repo (uploaded by GitHub Actions)
//  - /            mobile panel (watch / download / save videos, music upload, queue, run now)
//  - /api/*       panel API (cookie session, PANEL_PASSWORD)
//  - /api/bot/*   GitHub Actions API (GitHub OIDC token — no shared secret)
//  - /api/cron/run cron-job.org trigger + Worker cron every 5 min (panel times, once per slot)
import { PANEL_HTML } from "./panel.js";
import { refreshInstagram, socialBotApi, socialPanelApi } from "./social.js";
import { legalPages } from "./legal.js";
import { requestsBotApi, requestsPanelApi } from "./requests.js";
import { performanceApi } from "./performance.js";
import { previewBotApi, previewPanelApi } from "./preview.js";

const SESSION_DAYS = 30;
const KV_MAX = 25 * 1024 * 1024;
const STATE_KEYS = { queue: "state:queue.txt", cues: "state:cues.json", history: "state:history.json" };
const enc = new TextEncoder();

export default {
  // Cloudflare's own cron (every 5 min, wrangler.toml) — exact start times like 11:50;
  // cron-job.org stays as a backup. The KV slot key stops double runs.
  async scheduled(event, env, ctx) {
    ctx.waitUntil(cronRun(null, env).catch((e) => console.log("cron error", e)));
  },
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/" || url.pathname === "/index.html") {
        return new Response(PANEL_HTML, { headers: { "content-type": "text/html; charset=utf-8" } });
      }
      const legal = await legalPages(url, env);
      if (legal) return legal;
      if (url.pathname.startsWith("/api/bot/")) return await botApi(request, env, url);
      if (url.pathname === "/api/cron/run") return await cronRun(request, env);
      // public, read-only video URL (Instagram fetches the Reel from here)
      const pub = url.pathname.match(/^\/pub\/v\/(\d+)\.mp4$/);
      if (pub) return await serveAsset(request, env, pub[1], false);
      if (url.pathname === "/api/login") return await login(request, env);
      if (url.pathname === "/api/setup/password") return await setPassword(request, env);
      if (url.pathname === "/api/setup/status") {
        return json({ passwordSet: Boolean((await getAuth(env)) || env.PANEL_PASSWORD) });
      }
      if (url.pathname.startsWith("/api/")) {
        if (!(await validSession(request, env))) return json({ error: "Giriş gerekli" }, 401);
        return await panelApi(request, env, url);
      }
      return new Response("Not found", { status: 404 });
    } catch (err) {
      console.error(err);
      return json({ error: "Sunucu hatası" }, 500);
    }
  },
};

// ------------------------------------------------------------------ helpers
const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json", ...headers } });

function safeName(name) {
  const clean = (name || "").replace(/[\/\\\x00-\x1f<>:"|?*]/g, "_").trim();
  return clean && clean.length <= 200 ? clean : null;
}

function timingSafeEqual(a, b) {
  const x = enc.encode(a || ""), y = enc.encode(b || "");
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] || 0) ^ (y[i] || 0);
  return diff === 0;
}

async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(msg));
  return btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/[+/=]/g, (c) => ({ "+": "-", "/": "_", "=": "" })[c]);
}

function audioType(name) {
  const ext = name.split(".").pop().toLowerCase();
  return { mp3: "audio/mpeg", m4a: "audio/mp4", wav: "audio/wav", ogg: "audio/ogg", flac: "audio/flac",
    opus: "audio/ogg", aac: "audio/aac" }[ext] || "application/octet-stream";
}

// ------------------------------------------------------------------ music (KV)
async function listMusic(env, prefix = "music:") {
  const out = [];
  let cursor;
  do {
    const page = await env.KV.list({ prefix, cursor });
    out.push(...page.keys.map((k) => ({ name: k.name.slice(prefix.length), size: k.metadata?.size || 0, uploaded: k.metadata?.uploaded })));
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  return out;
}

async function putMusic(env, name, request, prefix = "music:") {
  const len = Number(request.headers.get("content-length") || 0);
  if (len > KV_MAX) return json({ error: "Dosya 25 MB'tan büyük olamaz" }, 413);
  const buf = await request.arrayBuffer();
  if (buf.byteLength > KV_MAX) return json({ error: "Dosya 25 MB'tan büyük olamaz" }, 413);
  if (!buf.byteLength) return json({ error: "Boş dosya" }, 400);
  await env.KV.put(`${prefix}${name}`, buf, { metadata: { size: buf.byteLength, uploaded: new Date().toISOString() } });
  return json({ ok: true });
}

// ------------------------------------------------------------------ auth
async function pbkdf2(password, saltB64) {
  const salt = Uint8Array.from(atob(saltB64), (c) => c.charCodeAt(0));
  const key = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: 100000 }, key, 256);
  return btoa(String.fromCharCode(...new Uint8Array(bits)));
}

async function getAuth(env) {
  return (await env.KV.get("auth:password", "json")) || null;   // {salt, hash}
}

async function sessionSecret(env) {
  const auth = await getAuth(env);
  return auth ? auth.hash : env.PANEL_PASSWORD || null;
}

async function issueSession(env) {
  const secret = await sessionSecret(env);
  const exp = Date.now() + SESSION_DAYS * 864e5;
  const token = `${exp}.${await hmac(secret, "session:" + exp)}`;
  return json({ ok: true }, 200, {
    "set-cookie": `session=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_DAYS * 86400}`,
  });
}

async function login(request, env) {
  if (request.method !== "POST") return json({ error: "POST" }, 405);
  const { password } = await request.json().catch(() => ({}));
  const auth = await getAuth(env);
  const ok = auth
    ? timingSafeEqual(await pbkdf2(password || "", auth.salt), auth.hash)
    : env.PANEL_PASSWORD && timingSafeEqual(password, env.PANEL_PASSWORD);
  if (!ok) {
    await new Promise((r) => setTimeout(r, 800)); // slow down guessing
    return json({ error: "Şifre yanlış" }, 401);
  }
  return issueSession(env);
}

// First visit only: the owner chooses the panel password (stored as a PBKDF2 hash).
async function setPassword(request, env) {
  if (request.method !== "POST") return json({ error: "POST" }, 405);
  if ((await getAuth(env)) || env.PANEL_PASSWORD) return json({ error: "Şifre zaten belirlenmiş" }, 409);
  const { password } = await request.json().catch(() => ({}));
  if (!password || password.length < 6) return json({ error: "Şifre en az 6 karakter olmalı" }, 400);
  const salt = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(16))));
  await env.KV.put("auth:password", JSON.stringify({ salt, hash: await pbkdf2(password, salt) }));
  return issueSession(env);
}

async function validSession(request, env) {
  const secret = await sessionSecret(env);
  if (!secret) return false;
  const m = (request.headers.get("cookie") || "").match(/(?:^|;\s*)session=([^;]+)/);
  if (!m) return false;
  const [exp, sig] = m[1].split(".");
  if (!exp || !sig || Number(exp) < Date.now()) return false;
  return timingSafeEqual(sig, await hmac(secret, "session:" + exp));
}

// ------------------------------------------------------------------ Pexels (free stock video)
async function pexelsSearch(key, query, n, page = 1) {
  const url = `https://api.pexels.com/videos/search?query=${encodeURIComponent(query)}&orientation=portrait&size=medium&per_page=${Math.min(40, n * 3)}&page=${page}`;
  const res = await fetch(url, { headers: { authorization: key } });
  if (!res.ok) return { error: res.status, clips: [] };
  const data = await res.json();
  const clips = [];
  for (const v of data.videos || []) {
    if (v.duration < 4) continue;
    // best portrait mp4 around 720p (small download, plenty for a 1/2-res texture)
    const files = (v.video_files || [])
      .filter((f) => f.file_type === "video/mp4" && f.height >= f.width && f.width >= 360)
      .sort((a, b) => Math.abs(a.width - 720) - Math.abs(b.width - 720));
    if (files[0]) clips.push({ id: v.id, url: files[0].link, w: files[0].width, h: files[0].height, dur: v.duration });
    if (clips.length >= n) break;
  }
  return { clips };
}

// Pixabay videos (free; mostly landscape — the bot crops to portrait)
async function pixabaySearch(key, query, n, page = 1) {
  const url = `https://pixabay.com/api/videos/?key=${encodeURIComponent(key)}&q=${encodeURIComponent(query)}&per_page=${Math.max(3, Math.min(50, n * 3))}&page=${page}&safesearch=true`;
  const res = await fetch(url);
  if (!res.ok) return { error: res.status, clips: [] };
  const data = await res.json();
  const clips = [];
  for (const h of data.hits || []) {
    if (h.duration < 4) continue;
    const f = (h.videos && (h.videos.medium?.url ? h.videos.medium : h.videos.small)) || null;
    if (f && f.url) clips.push({ id: "px" + h.id, url: f.url, w: f.width, h: f.height, dur: h.duration });
    if (clips.length >= n) break;
  }
  return { clips };
}

// ------------------------------------------------------------------ GitHub Actions OIDC
// The workflow proves who it is with a short-lived GitHub-signed JWT, so no shared
// secret has to be copied anywhere.
const OIDC_ISSUER = "https://token.actions.githubusercontent.com";
const b64urlBytes = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const b64urlJson = (s) => JSON.parse(new TextDecoder().decode(b64urlBytes(s)));

async function verifyActionsOidc(token, env) {
  const parts = (token || "").split(".");
  if (parts.length !== 3) return false;
  let header, claims;
  try { header = b64urlJson(parts[0]); claims = b64urlJson(parts[1]); } catch { return false; }
  if (header.alg !== "RS256" || claims.iss !== OIDC_ISSUER || claims.aud !== "reels-bot") return false;
  if ((claims.repository || "").toLowerCase() !== env.GITHUB_REPO.toLowerCase()) return false;
  if (!claims.exp || claims.exp * 1000 < Date.now()) return false;
  const jwks = await (await fetch(`${OIDC_ISSUER}/.well-known/jwks`, { cf: { cacheTtl: 3600 } })).json();
  const jwk = jwks.keys.find((k) => k.kid === header.kid);
  if (!jwk) return false;
  const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  return crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64urlBytes(parts[2]), enc.encode(parts[0] + "." + parts[1]));
}

async function botAuthorized(request, env) {
  const auth = request.headers.get("authorization") || "";
  if (env.BOT_TOKEN && timingSafeEqual(auth, `Bearer ${env.BOT_TOKEN}`)) return true;  // optional / local dev
  return auth.startsWith("Bearer ") && verifyActionsOidc(auth.slice(7), env);
}

// ------------------------------------------------------------------ bot API (GitHub Actions)
async function botApi(request, env, url) {
  if (!(await botAuthorized(request, env))) return json({ error: "unauthorized" }, 401);
  const action = url.pathname.slice("/api/bot/".length);
  const p = url.searchParams;

  if (action === "music" && request.method === "GET") return json({ music: await listMusic(env) });
  if (action === "broll" && request.method === "GET") return json({ broll: await listMusic(env, "broll:") });
  if (action === "pexels" && request.method === "GET") {
    const key = env.PEXELS_KEY || (await env.KV.get("auth:pexels_key"));
    if (!key) return json({ clips: [], disabled: true });
    const n = Math.max(1, Math.min(12, Number(p.get("n") || 6)));
    return json(await pexelsSearch(key, (p.get("q") || "nature").slice(0, 80), n, Number(p.get("page") || 1)));
  }
  if (action === "pixabay" && request.method === "GET") {
    const key = env.PIXABAY_KEY || (await env.KV.get("auth:pixabay_key"));
    if (!key) return json({ clips: [], disabled: true });
    const n = Math.max(1, Math.min(12, Number(p.get("n") || 6)));
    return json(await pixabaySearch(key, (p.get("q") || "nature").slice(0, 80), n, Number(p.get("page") || 1)));
  }
  if (action === "broll-file" && request.method === "GET") {
    const name = safeName(p.get("name"));
    const buf = name && (await env.KV.get(`broll:${name}`, "arrayBuffer"));
    return buf ? new Response(buf, { headers: { "content-type": "video/mp4" } }) : json({ error: "not found" }, 404);
  }
  if (action === "music-file" && request.method === "DELETE") {
    const name = safeName(p.get("name"));
    if (!name) return json({ error: "bad name" }, 400);
    await env.KV.delete(`music:${name}`);
    return json({ ok: true });
  }
  if (action === "music-file" && request.method === "GET") {
    const name = safeName(p.get("name"));
    const buf = name && (await env.KV.get(`music:${name}`, "arrayBuffer"));
    return buf ? new Response(buf, { headers: { "content-type": audioType(name) } }) : json({ error: "not found" }, 404);
  }
  const stateKey = STATE_KEYS[p.get("name")];
  if (action === "state" && stateKey && request.method === "GET") {
    const text = await env.KV.get(stateKey);
    return text === null ? json({ error: "not found" }, 404) : new Response(text);
  }
  if (action === "state" && stateKey && request.method === "PUT") {
    const text = await request.text();
    if (text.length > 1_000_000) return json({ error: "too big" }, 400);
    await env.KV.put(stateKey, text);
    return json({ ok: true });
  }
  const social = await socialBotApi(action, request, env);
  if (social) return social;
  const extra = (await requestsBotApi(action, request, env)) || (await previewBotApi(action, request, env, url));
  if (extra) return extra;
  return json({ error: "unknown action" }, 404);
}

// ------------------------------------------------------------------ GitHub
async function githubToken(env) {
  return env.GITHUB_TOKEN || (await env.KV.get("auth:github_token"));
}

async function github(env, path, init = {}) {
  const token = await githubToken(env);
  return fetch(`https://api.github.com/repos/${env.GITHUB_REPO}${path}`, {
    ...init,
    headers: {
      authorization: `Bearer ${token}`,
      accept: "application/vnd.github+json",
      "user-agent": "reels-bot-worker",
      "x-github-api-version": "2022-11-28",
      ...(init.headers || {}),
    },
  });
}

async function listVideos(env) {
  const res = await github(env, "/releases?per_page=40");
  if (!res.ok) throw new Error(`GitHub releases: ${res.status}`);
  const releases = await res.json();
  return releases
    .filter((r) => r.tag_name.startsWith("v-"))
    .map((r) => {
      const asset = (ext) => r.assets.find((a) => a.name.endsWith("." + ext));
      const mp4 = asset("mp4"), jpg = asset("jpg");
      return mp4 && {
        id: r.id, name: r.name || r.tag_name, created: r.created_at, caption: r.body || "",
        mp4: { id: mp4.id, size: mp4.size, name: mp4.name }, jpg: jpg && { id: jpg.id },
      };
    })
    .filter(Boolean);
}

// Size + body stream of a release asset (for server-side uploads, e.g. TikTok).
async function openAsset(env, assetId) {
  const meta = await github(env, `/releases/assets/${assetId}`);
  if (!meta.ok) return null;
  const { size } = await meta.json();
  const redirect = await github(env, `/releases/assets/${assetId}`, {
    headers: { accept: "application/octet-stream" }, redirect: "manual",
  });
  const location = redirect.headers.get("location");
  const res = location ? await fetch(location) : redirect;
  return res.ok && res.body ? { size, body: res.body } : null;
}

// Stream a private release asset to the phone (Range supported for scrubbing).
async function serveAsset(request, env, assetId, download) {
  const meta = await github(env, `/releases/assets/${assetId}`);
  if (!meta.ok) return new Response("Not found", { status: 404 });
  const { name, content_type: ctype } = await meta.json();
  const redirect = await github(env, `/releases/assets/${assetId}`, {
    headers: { accept: "application/octet-stream" }, redirect: "manual",
  });
  const location = redirect.headers.get("location");
  const range = request.headers.get("range");
  // signed storage URL must be fetched WITHOUT the GitHub auth header
  const upstream = location
    ? await fetch(location, { headers: range ? { range } : {} })
    : redirect;
  const headers = new Headers();
  for (const h of ["content-length", "content-range", "etag", "last-modified"]) {
    const v = upstream.headers.get(h);
    if (v) headers.set(h, v);
  }
  headers.set("content-type", ctype || "application/octet-stream");
  headers.set("accept-ranges", "bytes");
  headers.set("cache-control", "private, max-age=3600");
  if (download) headers.set("content-disposition", `attachment; filename*=UTF-8''${encodeURIComponent(name)}`);
  return new Response(upstream.body, { status: upstream.status, headers });
}

// ------------------------------------------------------------------ panel API
async function panelApi(request, env, url) {
  const path = url.pathname.slice("/api/".length);
  const method = request.method;
  const p = url.searchParams;
  const social = await socialPanelApi(path, request, env, url, { openAsset: (id) => openAsset(env, id) });
  if (social) return social;
  const extra = (await requestsPanelApi(path, request, env, async () => (await listMusic(env)).map((m) => m.name)))
    || (await previewPanelApi(path, request, env, url, github))
    || (path === "performance" && (await performanceApi(path, request, env, (await getSchedule(env)).times)));
  if (extra) return extra;

  if (path === "schedule" && method === "GET") return json(await getSchedule(env));
  if (path === "schedule" && method === "PUT") {
    const body = await request.json().catch(() => ({}));
    const times = (Array.isArray(body.times) ? body.times : String(body.times || "").split(/[ ,;]+/))
      .map((t) => t.trim()).filter((t) => /^([01]?\d|2[0-3]):[0-5]\d$/.test(t))
      .map((t) => t.padStart(5, "0"));
    const count = Number(body.count);
    if (!times.length || times.length > 6) return json({ error: "1-6 saat gir, ör. 08:00, 20:00" }, 400);
    if (!(count >= 1 && count <= 5)) return json({ error: "Video sayısı 1-5 olmalı" }, 400);
    await env.KV.put("settings:schedule", JSON.stringify({ times: [...new Set(times)].sort(), count }));
    return json({ ok: true });
  }
  if (path === "settings" && method === "GET") {
    return json({
      github: Boolean(await githubToken(env)),
      pexels: Boolean(env.PEXELS_KEY || (await env.KV.get("auth:pexels_key"))),
      pixabay: Boolean(env.PIXABAY_KEY || (await env.KV.get("auth:pixabay_key"))),
    });
  }
  if (path === "pexels-key" && method === "POST") {
    const { key } = await request.json().catch(() => ({}));
    if (!key || key.length < 20 || key.length > 200) return json({ error: "Geçersiz anahtar" }, 400);
    const test = await fetch("https://api.pexels.com/videos/search?query=ocean&per_page=1", { headers: { authorization: key } });
    if (!test.ok) return json({ error: `Pexels anahtarı çalışmadı (${test.status})` }, 400);
    await env.KV.put("auth:pexels_key", key);
    return json({ ok: true });
  }
  if (path === "pixabay-key" && method === "POST") {
    const { key } = await request.json().catch(() => ({}));
    if (!key || key.length < 10 || key.length > 200) return json({ error: "Geçersiz anahtar" }, 400);
    const test = await fetch(`https://pixabay.com/api/videos/?key=${encodeURIComponent(key)}&q=ocean&per_page=3`);
    if (!test.ok) return json({ error: `Pixabay anahtarı çalışmadı (${test.status})` }, 400);
    await env.KV.put("auth:pixabay_key", key);
    return json({ ok: true });
  }
  if (path === "github-token" && method === "POST") {
    const { token } = await request.json().catch(() => ({}));
    if (!token || token.length < 20 || token.length > 400) return json({ error: "Geçersiz token" }, 400);
    const check = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows`, {
      headers: { authorization: `Bearer ${token}`, accept: "application/vnd.github+json", "user-agent": "reels-bot-worker" },
    });
    if (!check.ok) return json({ error: `Token çalışmadı (GitHub ${check.status}). Repo ve izinleri kontrol et.` }, 400);
    await env.KV.put("auth:github_token", token);
    return json({ ok: true });
  }
  if (path === "videos" && method === "GET") {
    if (!(await githubToken(env))) return json({ videos: [], needsGithub: true });
    return json({ videos: await listVideos(env) });
  }
  if (path === "asset" && method === "GET") {
    const id = p.get("id");
    if (!/^\d+$/.test(id || "")) return json({ error: "bad id" }, 400);
    return serveAsset(request, env, id, p.get("dl") === "1");
  }
  if (path === "video" && method === "DELETE") {
    const id = p.get("id");
    if (!/^\d+$/.test(id || "")) return json({ error: "bad id" }, 400);
    const rel = await github(env, `/releases/${id}`);
    if (!rel.ok) return json({ error: "bulunamadı" }, 404);
    const { tag_name } = await rel.json();
    await github(env, `/releases/${id}`, { method: "DELETE" });
    await github(env, `/git/refs/tags/${encodeURIComponent(tag_name)}`, { method: "DELETE" });
    return json({ ok: true });
  }
  if (path === "music" && method === "GET") return json({ music: await listMusic(env) });
  if (path === "broll" && method === "GET") return json({ broll: await listMusic(env, "broll:") });
  if (path === "broll" && method === "PUT") {
    const name = safeName(p.get("name"));
    if (!name || !/\.(mp4|mov|webm|m4v|mkv)$/i.test(name)) return json({ error: "Desteklenmeyen video" }, 400);
    return putMusic(env, name, request, "broll:");
  }
  if (path === "broll" && method === "DELETE") {
    const name = safeName(p.get("name"));
    if (!name) return json({ error: "bad name" }, 400);
    await env.KV.delete(`broll:${name}`);
    return json({ ok: true });
  }
  if (path === "music" && method === "PUT") {
    const name = safeName(p.get("name"));
    if (!name || !/\.(mp3|m4a|wav|flac|ogg|opus|aac)$/i.test(name)) return json({ error: "Desteklenmeyen dosya" }, 400);
    return putMusic(env, name, request);
  }
  if (path === "music" && method === "DELETE") {
    const name = safeName(p.get("name"));
    if (!name) return json({ error: "bad name" }, 400);
    await env.KV.delete(`music:${name}`);
    return json({ ok: true });
  }
  if ((path === "queue" || path === "cues") && method === "GET") {
    return new Response((await env.KV.get(STATE_KEYS[path])) || "", { headers: { "content-type": "text/plain; charset=utf-8" } });
  }
  if ((path === "queue" || path === "cues") && method === "PUT") {
    const text = await request.text();
    if (text.length > 100_000) return json({ error: "çok büyük" }, 400);
    if (path === "cues") {
      try { JSON.parse(text || "{}"); } catch { return json({ error: "Başlangıç noktaları geçerli JSON değil" }, 400); }
    }
    await env.KV.put(STATE_KEYS[path], text);
    return json({ ok: true });
  }
  if (path === "run" && method === "POST") {
    // manual / test runs from the panel never remove the song from the list
    const body = await request.json().catch(() => ({}));
    return dispatch(env, { ...body, remove_song: "false" });
  }
  if (path === "runs" && method === "GET") return listRuns(env);
  if (path === "footage" && method === "GET") return json({ on: (await env.KV.get("settings:footage")) === "true" });
  if (path === "footage" && method === "PUT") {
    const b = await request.json().catch(() => ({}));
    await env.KV.put("settings:footage", b.on ? "true" : "false");
    return json({ ok: true, on: Boolean(b.on) });
  }
  return json({ error: "not found" }, 404);
}

// cron-job.org calls this every 15 minutes. No secret needed: a run only starts
// within 20 minutes after one of the scheduled times set in the panel (default
// 08:00, 2 videos) and only once per time slot per day.
async function getSchedule(env) {
  const saved = await env.KV.get("settings:schedule", "json");
  return saved || { times: ["08:00"], count: Number(env.DAILY_COUNT || 2) };
}

async function cronRun(request, env) {
  await refreshInstagram(env).catch(() => {});                // keep the IG token alive
  const now = new Date();
  const ist = new Date(now.getTime() + 3 * 3600e3);            // Türkiye = UTC+3
  const minutes = ist.getUTCHours() * 60 + ist.getUTCMinutes();
  const day = ist.toISOString().slice(0, 10);
  const { times, count } = await getSchedule(env);
  for (const hhmm of times) {
    const [h, m] = hhmm.split(":").map(Number);
    const slot = h * 60 + m;
    if (minutes < slot || minutes > slot + 20) continue;
    const key = `cron:${day}:${hhmm}`;
    if (await env.KV.get(key)) return json({ ok: false, skipped: `already ran ${hhmm}` });
    await env.KV.put(key, now.toISOString(), { expirationTtl: 3 * 86400 });
    return dispatch(env, { count: String(count), remove_song: "true" });
  }
  return json({ ok: false, skipped: "no scheduled time now", times });
}

async function dispatch(env, body) {
  if (!(await githubToken(env))) return json({ error: "Önce GitHub bağlantısını kur" }, 400);
  const inputs = {};
  // "Görüntü ekle" tick in the panel applies to every run (daily and manual)
  body = { ...body, footage: (await env.KV.get("settings:footage")) === "true" ? "true" : "false" };
  for (const k of ["count", "song", "start", "seconds", "remove_song", "footage"]) {
    if (body[k] !== undefined && body[k] !== "") inputs[k] = String(body[k]).slice(0, 120);
  }
  if (inputs.count && !/^[1-5]$/.test(inputs.count)) return json({ error: "Adet 1-5 olmalı" }, 400);
  const res = await github(env, `/actions/workflows/${env.WORKFLOW_FILE}/dispatches`, {
    method: "POST",
    body: JSON.stringify({ ref: "main", inputs }),
  });
  if (!res.ok) return json({ error: `GitHub: ${res.status}` }, 502);
  return json({ ok: true });
}

async function listRuns(env) {
  if (!(await githubToken(env))) return json({ runs: [], disabled: true });
  const res = await github(env, `/actions/workflows/${env.WORKFLOW_FILE}/runs?per_page=5`);
  if (!res.ok) return json({ runs: [], error: `GitHub: ${res.status}` });
  const data = await res.json();
  return json({
    runs: data.workflow_runs.map((r) => ({
      id: r.id, status: r.status, conclusion: r.conclusion, event: r.event,
      created: r.created_at, url: r.html_url,
    })),
  });
}
