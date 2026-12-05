// Auto-posting to Instagram Reels and YouTube Shorts.
//
// The owner connects each account ONCE from the panel with the platform's own
// consent screen (OAuth). Tokens are stored in KV and never shown anywhere.
//   Instagram: "Instagram API with Unified Login" (Facebook Login for Business
//              configuration → Business Integration System User token, never expires)
//   YouTube:   Data API v3, scope youtube.upload
//   TikTok:    Content Posting API (Direct Post), scope video.publish
// GitHub Actions asks the Worker to publish after each daily video.

const IG_GRAPH = "https://graph.facebook.com/v27.0";
// upload + read-only (view counts of our own Shorts for the stats learning)
const YT_SCOPE = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly";
const TT_API = "https://open.tiktokapis.com/v2";
const TT_SCOPE = "user.info.basic,video.publish";
const DEFAULT_AUTOPOST = { instagram: true, youtube: true, tiktok: true };

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

const redirectUri = (url, platform) => `${url.origin}/api/oauth/${platform}/callback`;

export async function socialStatus(env) {
  const [ig, yt, tt, cfg] = await Promise.all([
    env.KV.get("auth:ig", "json"), env.KV.get("auth:yt", "json"), env.KV.get("auth:tt", "json"),
    env.KV.get("settings:autopost", "json"),
  ]);
  return {
    instagram: { appSet: Boolean(ig?.appId && ig?.appSecret && ig?.configId), connected: Boolean(ig?.token), username: ig?.username || null },
    youtube: { appSet: Boolean(yt?.clientId), connected: Boolean(yt?.refresh), channel: yt?.channel || null },
    tiktok: { appSet: Boolean(tt?.clientKey && tt?.clientSecret), connected: Boolean(tt?.refresh), username: tt?.username || null },
    autopost: { ...DEFAULT_AUTOPOST, ...(cfg || {}) },
  };
}

// ------------------------------------------------------------------ panel (session) routes
export async function socialPanelApi(path, request, env, url) {
  const method = request.method;
  if (path === "social" && method === "GET") return json(await socialStatus(env));
  if (path === "social/app" && method === "POST") {
    // the owner pastes the app id/secret of their own Meta / Google app once
    const b = await request.json().catch(() => ({}));
    if (b.platform === "instagram") {
      // Meta app id + secret + the Unified-login configuration id (config_id is not secret)
      const cur = (await env.KV.get("auth:ig", "json")) || {};
      const appId = (b.appId || cur.appId || "").trim(), appSecret = (b.appSecret || cur.appSecret || "").trim();
      const configId = (b.configId || cur.configId || "").trim();
      if (!/^\d{6,20}$/.test(appId) || !appSecret) return json({ error: "Meta App ID / App Secret eksik" }, 400);
      if (configId && !/^\d{6,24}$/.test(configId)) return json({ error: "Configuration ID sadece rakam olmalı" }, 400);
      await env.KV.put("auth:ig", JSON.stringify({ ...cur, appId, appSecret, configId }));
    } else if (b.platform === "youtube") {
      if (!(b.appId || "").endsWith(".apps.googleusercontent.com") || !(b.appSecret || "").length) {
        return json({ error: "Client ID '.apps.googleusercontent.com' ile bitmeli" }, 400);
      }
      const cur = (await env.KV.get("auth:yt", "json")) || {};
      await env.KV.put("auth:yt", JSON.stringify({ ...cur, clientId: b.appId, clientSecret: b.appSecret }));
    } else if (b.platform === "tiktok") {
      const cur = (await env.KV.get("auth:tt", "json")) || {};
      const clientKey = (b.appId || cur.clientKey || "").trim(), clientSecret = (b.appSecret || cur.clientSecret || "").trim();
      if (!/^[A-Za-z0-9]{8,40}$/.test(clientKey) || !clientSecret) return json({ error: "TikTok Client Key / Secret eksik" }, 400);
      await env.KV.put("auth:tt", JSON.stringify({ ...cur, clientKey, clientSecret }));
    } else return json({ error: "platform?" }, 400);
    return json({ ok: true });
  }
  if (path === "social/autopost" && method === "PUT") {
    const b = await request.json().catch(() => ({}));
    await env.KV.put("settings:autopost", JSON.stringify({
      instagram: Boolean(b.instagram), youtube: Boolean(b.youtube), tiktok: b.tiktok === undefined ? true : Boolean(b.tiktok),
    }));
    return json({ ok: true });
  }
  if (path === "social/disconnect" && method === "POST") {
    const b = await request.json().catch(() => ({}));
    const key = { instagram: "auth:ig", youtube: "auth:yt", tiktok: "auth:tt" }[b.platform] || null;
    if (!key) return json({ error: "platform?" }, 400);
    const cur = (await env.KV.get(key, "json")) || {};
    delete cur.token; delete cur.refresh; delete cur.userId; delete cur.username; delete cur.channel;
    await env.KV.put(key, JSON.stringify(cur));
    return json({ ok: true });
  }
  // ---- OAuth start: redirect to the platform's consent screen
  if (path === "oauth/instagram/start") {
    const ig = await env.KV.get("auth:ig", "json");
    if (!ig?.appId) return new Response("Önce Instagram App ID/Secret kaydet.", { status: 400 });
    if (!ig.configId) return new Response("Önce Configuration ID kaydet.", { status: 400 });
    const u = new URL("https://www.facebook.com/dialog/oauth");
    u.searchParams.set("client_id", ig.appId);
    u.searchParams.set("config_id", ig.configId);
    u.searchParams.set("redirect_uri", redirectUri(url, "instagram"));
    u.searchParams.set("response_type", "code");
    u.searchParams.set("prompt", "login");
    return Response.redirect(u.toString(), 302);
  }
  if (path === "oauth/youtube/start") {
    const yt = await env.KV.get("auth:yt", "json");
    if (!yt?.clientId) return new Response("Önce YouTube Client ID/Secret kaydet.", { status: 400 });
    const u = new URL("https://accounts.google.com/o/oauth2/v2/auth");
    u.searchParams.set("client_id", yt.clientId);
    u.searchParams.set("redirect_uri", redirectUri(url, "youtube"));
    u.searchParams.set("response_type", "code");
    u.searchParams.set("scope", YT_SCOPE);
    u.searchParams.set("access_type", "offline");
    u.searchParams.set("prompt", "consent");
    return Response.redirect(u.toString(), 302);
  }
  if (path === "oauth/tiktok/start") {
    const tt = await env.KV.get("auth:tt", "json");
    if (!tt?.clientKey) return new Response("Önce TikTok Client Key/Secret kaydet.", { status: 400 });
    const state = crypto.randomUUID();                        // anti-CSRF, checked in the callback
    await env.KV.put(`oauth:tt:${state}`, "1", { expirationTtl: 900 });
    const u = new URL("https://www.tiktok.com/v2/auth/authorize/");
    u.searchParams.set("client_key", tt.clientKey);
    u.searchParams.set("response_type", "code");
    u.searchParams.set("scope", TT_SCOPE);
    u.searchParams.set("redirect_uri", redirectUri(url, "tiktok"));
    u.searchParams.set("state", state);
    return Response.redirect(u.toString(), 302);
  }
  // ---- OAuth callbacks (the owner's browser comes back here, still logged in)
  if (path === "oauth/tiktok/callback") return ttCallback(env, url);
  if (path === "oauth/instagram/callback") return igCallback(env, url);
  if (path === "oauth/youtube/callback") return ytCallback(env, url);
  return null;
}

const done = (msg) => new Response(
  `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><body style="font:18px system-ui;background:#0b0d14;color:#eee;padding:30px">${msg}<p><a style="color:#43e0c0" href="/">← Panele dön</a></p>`,
  { headers: { "content-type": "text/html; charset=utf-8" } });

async function igCallback(env, url) {
  const code = url.searchParams.get("code");
  const ig = (await env.KV.get("auth:ig", "json")) || {};
  if (!code || !ig.appId) return done("❌ Instagram bağlantısı iptal edildi.");
  // Unified login: server-to-server code exchange → Business Integration System User token
  const q = new URLSearchParams({
    client_id: ig.appId, client_secret: ig.appSecret, code, redirect_uri: redirectUri(url, "instagram"),
  });
  const r1 = await fetch(`${IG_GRAPH}/oauth/access_token?${q}`);
  const tok = await r1.json().catch(() => ({}));
  if (!r1.ok || !tok.access_token) return done("❌ Instagram token alınamadı: " + (tok.error?.message || r1.status));
  const token = tok.access_token;
  const r2 = await fetch(`${IG_GRAPH}/me/assigned_instagram_accounts?fields=id,username&access_token=${encodeURIComponent(token)}`);
  const accts = (await r2.json().catch(() => ({}))).data || [];
  if (!accts.length) return done("❌ Giriş tamam ama hiçbir Instagram hesabı paylaşılmadı. Tekrar bağlan ve whisperr.music hesabını seç.");
  const pick = accts.find((a) => /whisperr/i.test(a.username || "")) || accts[0];
  await env.KV.put("auth:ig", JSON.stringify({ ...ig, token, userId: String(pick.id), username: pick.username || null }));
  return done(`✅ Instagram bağlandı${pick.username ? " (@" + pick.username + ")" : ""}. Günlük videolar otomatik paylaşılacak.`);
}

async function ttToken(tt, params) {
  const r = await fetch(`${TT_API}/oauth/token/`, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_key: tt.clientKey, client_secret: tt.clientSecret, ...params }),
  });
  return r.json().catch(() => ({}));
}

async function ttCallback(env, url) {
  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state") || "";
  const tt = (await env.KV.get("auth:tt", "json")) || {};
  if (!code || !tt.clientKey) return done("❌ TikTok bağlantısı iptal edildi: " + (url.searchParams.get("error_description") || ""));
  if (!(await env.KV.get(`oauth:tt:${state}`))) return done("❌ Bağlantı süresi doldu, panelden tekrar dene.");
  await env.KV.delete(`oauth:tt:${state}`);
  const tok = await ttToken(tt, { code, grant_type: "authorization_code", redirect_uri: redirectUri(url, "tiktok") });
  if (!tok.refresh_token) return done("❌ TikTok token alınamadı: " + (tok.error_description || tok.error || "?"));
  const info = await (await fetch(`${TT_API}/post/publish/creator_info/query/`, {
    method: "POST", headers: { authorization: `Bearer ${tok.access_token}`, "content-type": "application/json; charset=UTF-8" },
  })).json().catch(() => ({}));
  const username = info?.data?.creator_username || null;
  await env.KV.put("auth:tt", JSON.stringify({ ...tt, refresh: tok.refresh_token, openId: tok.open_id, username }));
  return done(`✅ TikTok bağlandı${username ? " (@" + username + ")" : ""}. Günlük videolar otomatik yüklenecek.`);
}

async function ytCallback(env, url) {
  const code = url.searchParams.get("code");
  const yt = (await env.KV.get("auth:yt", "json")) || {};
  if (!code || !yt.clientId) return done("❌ YouTube bağlantısı iptal edildi.");
  const r = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    body: new URLSearchParams({
      code, client_id: yt.clientId, client_secret: yt.clientSecret,
      redirect_uri: redirectUri(url, "youtube"), grant_type: "authorization_code",
    }),
  });
  const tok = await r.json().catch(() => ({}));
  if (!r.ok || !tok.refresh_token) return done("❌ YouTube token alınamadı: " + (tok.error_description || tok.error || r.status));
  await env.KV.put("auth:yt", JSON.stringify({ ...yt, refresh: tok.refresh_token }));
  return done("✅ YouTube bağlandı. Günlük videolar Shorts olarak otomatik yüklenecek.");
}

// Unified-login system-user tokens never expire, so nothing to refresh. Kept so the
// daily cron call in index.js stays harmless.
export async function refreshInstagram() {}

// ------------------------------------------------------------------ bot (GitHub Actions) routes
export async function socialBotApi(action, request, env) {
  const cfg = { ...DEFAULT_AUTOPOST, ...((await env.KV.get("settings:autopost", "json")) || {}) };
  if (action === "social/ig-create" && request.method === "POST") {
    const ig = await env.KV.get("auth:ig", "json");
    if (!cfg.instagram || !ig?.token) return json({ skipped: true });
    const { video_url, caption } = await request.json();
    const body = new URLSearchParams({ media_type: "REELS", video_url, caption: (caption || "").slice(0, 2200), access_token: ig.token });
    const r = await fetch(`${IG_GRAPH}/${ig.userId}/media`, { method: "POST", body });
    const j = await r.json().catch(() => ({}));
    return json(r.ok ? { id: j.id } : { error: j.error?.message || r.status }, r.ok ? 200 : 502);
  }
  if (action === "social/ig-status" && request.method === "GET") {
    const ig = await env.KV.get("auth:ig", "json");
    const id = new URL(request.url).searchParams.get("id");
    const r = await fetch(`${IG_GRAPH}/${encodeURIComponent(id)}?fields=status_code,status&access_token=${encodeURIComponent(ig.token)}`);
    return json(await r.json().catch(() => ({})));
  }
  if (action === "social/ig-publish" && request.method === "POST") {
    const ig = await env.KV.get("auth:ig", "json");
    const { id } = await request.json();
    const r = await fetch(`${IG_GRAPH}/${ig.userId}/media_publish`, {
      method: "POST", body: new URLSearchParams({ creation_id: id, access_token: ig.token }),
    });
    const j = await r.json().catch(() => ({}));
    return json(r.ok ? { media_id: j.id } : { error: j.error?.message || r.status }, r.ok ? 200 : 502);
  }
  if (action === "social/ig-insights" && request.method === "GET") {
    // per-Reel numbers for the bot's "what works" learning (needs the insights permission)
    const ig = await env.KV.get("auth:ig", "json");
    if (!ig?.token) return json({ skipped: true });
    const id = new URL(request.url).searchParams.get("id") || "";
    if (!/^\d{5,30}$/.test(id)) return json({ error: "id?" }, 400);
    const r = await fetch(`${IG_GRAPH}/${id}/insights?metric=views,reach,saved,shares,likes,comments&access_token=${encodeURIComponent(ig.token)}`);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) return json({ error: j.error?.message || r.status }, 502);
    const out = {};
    for (const m of j.data || []) out[m.name] = m.values?.[0]?.value ?? m.total_value?.value ?? 0;
    return json(out);
  }
  if (action === "social/tt-token" && request.method === "GET") {
    // TikTok refresh tokens rotate: store the new one every time
    const tt = await env.KV.get("auth:tt", "json");
    if (!cfg.tiktok || !tt?.refresh) return json({ skipped: true });
    const tok = await ttToken(tt, { grant_type: "refresh_token", refresh_token: tt.refresh });
    if (!tok.access_token) return json({ error: tok.error_description || tok.error || "refresh failed" }, 502);
    await env.KV.put("auth:tt", JSON.stringify({ ...tt, refresh: tok.refresh_token || tt.refresh }));
    return json({ access_token: tok.access_token });
  }
  if (action === "social/yt-token" && request.method === "GET") {
    const yt = await env.KV.get("auth:yt", "json");
    if (!cfg.youtube || !yt?.refresh) return json({ skipped: true });
    const r = await fetch("https://oauth2.googleapis.com/token", {
      method: "POST",
      body: new URLSearchParams({ client_id: yt.clientId, client_secret: yt.clientSecret, refresh_token: yt.refresh, grant_type: "refresh_token" }),
    });
    const j = await r.json().catch(() => ({}));
    return json(j.access_token ? { access_token: j.access_token } : { error: j.error_description || j.error || r.status }, j.access_token ? 200 : 502);
  }
  return null;
}
