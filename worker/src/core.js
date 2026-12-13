// Shared by both bots (worker/ and story_worker/): login, GitHub OIDC check, GitHub API,
// release files. The password lives in env.AUTH_KV when a bot has one (story bot: the
// same password as the main panel), otherwise in env.KV.
const SESSION_DAYS = 30;
const enc = new TextEncoder();
const authKv = (env) => env.AUTH_KV || env.KV;

// ------------------------------------------------------------------ helpers
export const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json", ...headers } });

export function safeName(name) {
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

// ------------------------------------------------------------------ auth
async function pbkdf2(password, saltB64) {
  const salt = Uint8Array.from(atob(saltB64), (c) => c.charCodeAt(0));
  const key = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: 100000 }, key, 256);
  return btoa(String.fromCharCode(...new Uint8Array(bits)));
}

export async function getAuth(env) {
  return (await authKv(env).get("auth:password", "json")) || null;   // {salt, hash}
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

export async function login(request, env) {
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
export async function setPassword(request, env) {
  if (request.method !== "POST") return json({ error: "POST" }, 405);
  if ((await getAuth(env)) || env.PANEL_PASSWORD) return json({ error: "Şifre zaten belirlenmiş" }, 409);
  const { password } = await request.json().catch(() => ({}));
  if (!password || password.length < 6) return json({ error: "Şifre en az 6 karakter olmalı" }, 400);
  const salt = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(16))));
  await authKv(env).put("auth:password", JSON.stringify({ salt, hash: await pbkdf2(password, salt) }));
  return issueSession(env);
}

export async function validSession(request, env) {
  const secret = await sessionSecret(env);
  if (!secret) return false;
  const m = (request.headers.get("cookie") || "").match(/(?:^|;\s*)session=([^;]+)/);
  if (!m) return false;
  const [exp, sig] = m[1].split(".");
  if (!exp || !sig || Number(exp) < Date.now()) return false;
  return timingSafeEqual(sig, await hmac(secret, "session:" + exp));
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

export async function botAuthorized(request, env) {
  const auth = request.headers.get("authorization") || "";
  if (env.BOT_TOKEN && timingSafeEqual(auth, `Bearer ${env.BOT_TOKEN}`)) return true;  // optional / local dev
  return auth.startsWith("Bearer ") && verifyActionsOidc(auth.slice(7), env);
}

// ------------------------------------------------------------------ GitHub
export async function githubToken(env) {
  return env.GITHUB_TOKEN || (await authKv(env).get("auth:github_token"));
}

export async function github(env, path, init = {}) {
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

// Size + body stream of a release asset (for server-side uploads, e.g. TikTok).
export async function openAsset(env, assetId) {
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
export async function serveAsset(request, env, assetId, download) {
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
