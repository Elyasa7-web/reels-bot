// Reels Bot backend on Cloudflare Workers (free plan, no card needed).
//  - Music, queue, cues, history → Workers KV
//  - Videos → GitHub Releases of the private repo (uploaded by GitHub Actions)
//  - /            mobile panel (watch / download / save videos, music upload, queue, run now)
//  - /api/*       panel API (cookie session, PANEL_PASSWORD)
//  - /api/bot/*   GitHub Actions API (Bearer BOT_TOKEN)
//  - /api/cron/run cron-job.org trigger (Bearer CRON_TOKEN)
import { PANEL_HTML } from "./panel.js";

const SESSION_DAYS = 30;
const KV_MAX = 25 * 1024 * 1024;
const STATE_KEYS = { queue: "state:queue.txt", cues: "state:cues.json", history: "state:history.json" };
const enc = new TextEncoder();

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/" || url.pathname === "/index.html") {
        return new Response(PANEL_HTML, { headers: { "content-type": "text/html; charset=utf-8" } });
      }
      if (url.pathname.startsWith("/api/bot/")) return await botApi(request, env, url);
      if (url.pathname === "/api/cron/run") return await cronRun(request, env);
      if (url.pathname === "/api/login") return await login(request, env);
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
async function listMusic(env) {
  const out = [];
  let cursor;
  do {
    const page = await env.KV.list({ prefix: "music:", cursor });
    out.push(...page.keys.map((k) => ({ name: k.name.slice(6), size: k.metadata?.size || 0, uploaded: k.metadata?.uploaded })));
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  return out;
}

async function putMusic(env, name, request) {
  const len = Number(request.headers.get("content-length") || 0);
  if (len > KV_MAX) return json({ error: "Şarkı 25 MB'tan büyük olamaz" }, 413);
  const buf = await request.arrayBuffer();
  if (buf.byteLength > KV_MAX) return json({ error: "Şarkı 25 MB'tan büyük olamaz" }, 413);
  if (!buf.byteLength) return json({ error: "Boş dosya" }, 400);
  await env.KV.put(`music:${name}`, buf, { metadata: { size: buf.byteLength, uploaded: new Date().toISOString() } });
  return json({ ok: true });
}

// ------------------------------------------------------------------ auth
async function login(request, env) {
  if (request.method !== "POST") return json({ error: "POST" }, 405);
  if (!env.PANEL_PASSWORD) return json({ error: "PANEL_PASSWORD ayarlanmamış" }, 500);
  const { password } = await request.json().catch(() => ({}));
  if (!timingSafeEqual(password, env.PANEL_PASSWORD)) {
    await new Promise((r) => setTimeout(r, 800)); // slow down guessing
    return json({ error: "Şifre yanlış" }, 401);
  }
  const exp = Date.now() + SESSION_DAYS * 864e5;
  const token = `${exp}.${await hmac(env.PANEL_PASSWORD, "session:" + exp)}`;
  return json({ ok: true }, 200, {
    "set-cookie": `session=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_DAYS * 86400}`,
  });
}

async function validSession(request, env) {
  if (!env.PANEL_PASSWORD) return false;
  const m = (request.headers.get("cookie") || "").match(/(?:^|;\s*)session=([^;]+)/);
  if (!m) return false;
  const [exp, sig] = m[1].split(".");
  if (!exp || !sig || Number(exp) < Date.now()) return false;
  return timingSafeEqual(sig, await hmac(env.PANEL_PASSWORD, "session:" + exp));
}

// ------------------------------------------------------------------ bot API (GitHub Actions)
async function botApi(request, env, url) {
  const auth = request.headers.get("authorization") || "";
  if (!env.BOT_TOKEN || !timingSafeEqual(auth, `Bearer ${env.BOT_TOKEN}`)) return json({ error: "unauthorized" }, 401);
  const action = url.pathname.slice("/api/bot/".length);
  const p = url.searchParams;

  if (action === "music" && request.method === "GET") return json({ music: await listMusic(env) });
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
  return json({ error: "unknown action" }, 404);
}

// ------------------------------------------------------------------ GitHub
async function github(env, path, init = {}) {
  return fetch(`https://api.github.com/repos/${env.GITHUB_REPO}${path}`, {
    ...init,
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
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

  if (path === "videos" && method === "GET") {
    if (!env.GITHUB_TOKEN) return json({ videos: [], error: "GITHUB_TOKEN ayarlanmamış" });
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
  if (path === "run" && method === "POST") return dispatch(env, await request.json().catch(() => ({})));
  if (path === "runs" && method === "GET") return listRuns(env);
  return json({ error: "not found" }, 404);
}

// Called by cron-job.org every day at 08:00 (Europe/Istanbul) with header
// "Authorization: Bearer <CRON_TOKEN>". Starts the daily run.
async function cronRun(request, env) {
  const auth = request.headers.get("authorization") || "";
  if (!env.CRON_TOKEN || !timingSafeEqual(auth, `Bearer ${env.CRON_TOKEN}`)) return json({ error: "unauthorized" }, 401);
  return dispatch(env, { count: env.DAILY_COUNT || "2" });
}

async function dispatch(env, body) {
  if (!env.GITHUB_TOKEN) return json({ error: "GITHUB_TOKEN ayarlanmamış" }, 400);
  const inputs = {};
  for (const k of ["count", "song", "start", "seconds"]) {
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
  if (!env.GITHUB_TOKEN) return json({ runs: [], disabled: true });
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
