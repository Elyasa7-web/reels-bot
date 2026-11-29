// Reels Bot backend on Cloudflare Workers + R2.
//  - /            mobile panel (videos: watch / download / save, music upload, queue, run now)
//  - /api/*       panel API (cookie session, PANEL_PASSWORD)
//  - /api/bot/*   GitHub Actions API (Bearer BOT_TOKEN)
import { PANEL_HTML } from "./panel.js";

const PREFIXES = ["music/", "videos/", "state/"];
const SESSION_DAYS = 30;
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

function safeKey(key) {
  if (!key || key.includes("..") || key.includes("\\") || key.length > 300) return null;
  return PREFIXES.some((p) => key.startsWith(p)) ? key : null;
}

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

async function listAll(bucket, prefix) {
  const out = [];
  let cursor;
  do {
    const page = await bucket.list({ prefix, cursor, include: ["httpMetadata"] });
    out.push(...page.objects.map((o) => ({ key: o.key, size: o.size, uploaded: o.uploaded })));
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return out;
}

// Serve an R2 object with Range support (so phones can scrub/stream videos).
async function serveObject(request, env, key, download) {
  const range = request.headers.get("range");
  const obj = await env.BUCKET.get(key, range ? { range: request.headers } : {});
  if (!obj) return new Response("Not found", { status: 404 });
  const headers = new Headers();
  obj.writeHttpMetadata(headers);
  headers.set("etag", obj.httpEtag);
  headers.set("accept-ranges", "bytes");
  headers.set("cache-control", "private, max-age=3600");
  if (!headers.get("content-type")) headers.set("content-type", guessType(key));
  if (download) {
    const name = key.split("/").pop();
    headers.set("content-disposition", `attachment; filename*=UTF-8''${encodeURIComponent(name)}`);
  }
  if (range && obj.range) {
    const { offset = 0, length = obj.size - offset } = obj.range;
    headers.set("content-range", `bytes ${offset}-${offset + length - 1}/${obj.size}`);
    headers.set("content-length", String(length));
    return new Response(obj.body, { status: 206, headers });
  }
  headers.set("content-length", String(obj.size));
  return new Response(obj.body, { headers });
}

function guessType(key) {
  const ext = key.split(".").pop().toLowerCase();
  return { mp4: "video/mp4", jpg: "image/jpeg", txt: "text/plain; charset=utf-8", json: "application/json",
    mp3: "audio/mpeg", m4a: "audio/mp4", wav: "audio/wav", ogg: "audio/ogg", flac: "audio/flac" }[ext]
    || "application/octet-stream";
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
  const p = url.searchParams;
  const action = url.pathname.slice("/api/bot/".length);

  if (action === "list") {
    const prefix = safeKey(p.get("prefix"));
    if (!prefix) return json({ error: "bad prefix" }, 400);
    return json({ objects: await listAll(env.BUCKET, prefix) });
  }
  const key = safeKey(p.get("key"));
  if (!key) return json({ error: "bad key" }, 400);
  const httpMetadata = { contentType: guessType(key) };

  if (action === "get" && request.method === "GET") return serveObject(request, env, key, false);
  if (action === "put" && request.method === "PUT") {
    await env.BUCKET.put(key, request.body, { httpMetadata });
    return json({ ok: true });
  }
  if (action === "mpu/create" && request.method === "POST") {
    const up = await env.BUCKET.createMultipartUpload(key, { httpMetadata });
    return json({ uploadId: up.uploadId });
  }
  if (action === "mpu/part" && request.method === "PUT") {
    const up = env.BUCKET.resumeMultipartUpload(key, p.get("uploadId"));
    const part = await up.uploadPart(Number(p.get("part")), request.body);
    return json(part);
  }
  if (action === "mpu/complete" && request.method === "POST") {
    const up = env.BUCKET.resumeMultipartUpload(key, p.get("uploadId"));
    const { parts } = await request.json();
    await up.complete(parts);
    return json({ ok: true });
  }
  return json({ error: "unknown action" }, 404);
}

// ------------------------------------------------------------------ panel API
async function panelApi(request, env, url) {
  const path = url.pathname.slice("/api/".length);
  const method = request.method;

  if (path === "videos" && method === "GET") {
    const objs = await listAll(env.BUCKET, "videos/");
    const byBase = {};
    for (const o of objs) {
      const name = o.key.slice("videos/".length);
      const base = name.replace(/\.(mp4|jpg|txt)$/, "");
      const ext = name.split(".").pop();
      (byBase[base] ||= { id: base })[ext] = o;
    }
    const items = Object.values(byBase).filter((v) => v.mp4).sort((a, b) => (a.id < b.id ? 1 : -1));
    for (const v of items) {
      if (v.txt) v.caption = await (await env.BUCKET.get(v.txt.key))?.text();
    }
    return json({ videos: items });
  }
  if (path === "file" && method === "GET") {
    const key = safeKey(url.searchParams.get("key"));
    if (!key) return json({ error: "bad key" }, 400);
    return serveObject(request, env, key, url.searchParams.get("dl") === "1");
  }
  if (path === "video" && method === "DELETE") {
    const id = safeName(url.searchParams.get("id"));
    if (!id) return json({ error: "bad id" }, 400);
    await env.BUCKET.delete(["mp4", "jpg", "txt"].map((e) => `videos/${id}.${e}`));
    return json({ ok: true });
  }
  if (path === "music" && method === "GET") {
    return json({ music: (await listAll(env.BUCKET, "music/")).filter((o) => !o.key.endsWith("cues.json")) });
  }
  if (path === "music" && method === "PUT") {
    const name = safeName(url.searchParams.get("name"));
    if (!name || !/\.(mp3|m4a|wav|flac|ogg|opus|aac)$/i.test(name)) return json({ error: "Desteklenmeyen dosya" }, 400);
    await env.BUCKET.put(`music/${name}`, request.body, { httpMetadata: { contentType: guessType(name) } });
    return json({ ok: true });
  }
  if (path === "music" && method === "DELETE") {
    const name = safeName(url.searchParams.get("name"));
    if (!name || name === "cues.json") return json({ error: "bad name" }, 400);
    await env.BUCKET.delete(`music/${name}`);
    return json({ ok: true });
  }
  const textKeys = { queue: "state/queue.txt", cues: "music/cues.json" };
  if (textKeys[path] && method === "GET") {
    const obj = await env.BUCKET.get(textKeys[path]);
    return new Response(obj ? await obj.text() : "", { headers: { "content-type": "text/plain; charset=utf-8" } });
  }
  if (textKeys[path] && method === "PUT") {
    const text = await request.text();
    if (text.length > 100_000) return json({ error: "çok büyük" }, 400);
    if (path === "cues") {
      try { JSON.parse(text || "{}"); } catch { return json({ error: "cues.json geçerli JSON değil" }, 400); }
    }
    await env.BUCKET.put(textKeys[path], text, { httpMetadata: { contentType: guessType(textKeys[path]) } });
    return json({ ok: true });
  }
  if (path === "run" && method === "POST") return runWorkflow(request, env);
  if (path === "runs" && method === "GET") return listRuns(env);
  return json({ error: "not found" }, 404);
}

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

// Called by cron-job.org every day at 08:00 (Europe/Istanbul) with header
// "Authorization: Bearer <CRON_TOKEN>". Starts the daily 2-video run.
async function cronRun(request, env) {
  const auth = request.headers.get("authorization") || "";
  if (!env.CRON_TOKEN || !timingSafeEqual(auth, `Bearer ${env.CRON_TOKEN}`)) return json({ error: "unauthorized" }, 401);
  const count = env.DAILY_COUNT || "2";
  return dispatch(env, { count });
}

async function runWorkflow(request, env) {
  const body = await request.json().catch(() => ({}));
  return dispatch(env, body);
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
