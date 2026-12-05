// Auto-posting to Instagram Reels and YouTube Shorts.
//
// The owner connects each account ONCE from the panel with the platform's own
// consent screen (OAuth). Tokens are stored in KV and never shown anywhere.
//   Instagram: "Instagram API with Instagram Login" (professional account)
//   YouTube:   Data API v3, scope youtube.upload
// GitHub Actions asks the Worker to publish after each daily video.

const IG_GRAPH = "https://graph.instagram.com/v21.0";
const YT_SCOPE = "https://www.googleapis.com/auth/youtube.upload";

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

const redirectUri = (url, platform) => `${url.origin}/api/oauth/${platform}/callback`;

export async function socialStatus(env) {
  const [ig, yt, cfg] = await Promise.all([
    env.KV.get("auth:ig", "json"), env.KV.get("auth:yt", "json"), env.KV.get("settings:autopost", "json"),
  ]);
  return {
    instagram: { appSet: Boolean(ig?.appId), connected: Boolean(ig?.token), username: ig?.username || null },
    youtube: { appSet: Boolean(yt?.clientId), connected: Boolean(yt?.refresh), channel: yt?.channel || null },
    autopost: cfg || { instagram: true, youtube: true },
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
      if (!/^\d{6,20}$/.test(b.appId || "") || !(b.appSecret || "").length) return json({ error: "App ID / Secret eksik" }, 400);
      const cur = (await env.KV.get("auth:ig", "json")) || {};
      await env.KV.put("auth:ig", JSON.stringify({ ...cur, appId: b.appId, appSecret: b.appSecret }));
    } else if (b.platform === "youtube") {
      if (!(b.appId || "").endsWith(".apps.googleusercontent.com") || !(b.appSecret || "").length) {
        return json({ error: "Client ID '.apps.googleusercontent.com' ile bitmeli" }, 400);
      }
      const cur = (await env.KV.get("auth:yt", "json")) || {};
      await env.KV.put("auth:yt", JSON.stringify({ ...cur, clientId: b.appId, clientSecret: b.appSecret }));
    } else return json({ error: "platform?" }, 400);
    return json({ ok: true });
  }
  if (path === "social/autopost" && method === "PUT") {
    const b = await request.json().catch(() => ({}));
    await env.KV.put("settings:autopost", JSON.stringify({ instagram: Boolean(b.instagram), youtube: Boolean(b.youtube) }));
    return json({ ok: true });
  }
  if (path === "social/disconnect" && method === "POST") {
    const b = await request.json().catch(() => ({}));
    const key = b.platform === "instagram" ? "auth:ig" : b.platform === "youtube" ? "auth:yt" : null;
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
    const u = new URL("https://www.instagram.com/oauth/authorize");
    u.searchParams.set("client_id", ig.appId);
    u.searchParams.set("redirect_uri", redirectUri(url, "instagram"));
    u.searchParams.set("response_type", "code");
    u.searchParams.set("scope", "instagram_business_basic,instagram_business_content_publish");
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
  // ---- OAuth callbacks (the owner's browser comes back here, still logged in)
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
  const form = new URLSearchParams({
    client_id: ig.appId, client_secret: ig.appSecret, grant_type: "authorization_code",
    redirect_uri: redirectUri(url, "instagram"), code,
  });
  const r1 = await fetch("https://api.instagram.com/oauth/access_token", { method: "POST", body: form });
  const short = await r1.json().catch(() => ({}));
  if (!r1.ok || !short.access_token) return done("❌ Instagram token alınamadı: " + (short.error_message || r1.status));
  const r2 = await fetch(`https://graph.instagram.com/access_token?grant_type=ig_exchange_token&client_secret=${encodeURIComponent(ig.appSecret)}&access_token=${encodeURIComponent(short.access_token)}`);
  const long = await r2.json().catch(() => ({}));
  const token = long.access_token || short.access_token;
  const me = await (await fetch(`${IG_GRAPH}/me?fields=user_id,username&access_token=${encodeURIComponent(token)}`)).json().catch(() => ({}));
  await env.KV.put("auth:ig", JSON.stringify({
    ...ig, token, userId: String(me.user_id || short.user_id), username: me.username || null, refreshed: Date.now(),
  }));
  return done(`✅ Instagram bağlandı${me.username ? " (@" + me.username + ")" : ""}. Günlük videolar otomatik paylaşılacak.`);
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

// Instagram long-lived tokens last 60 days: refresh when older than 20 days.
export async function refreshInstagram(env) {
  const ig = await env.KV.get("auth:ig", "json");
  if (!ig?.token || Date.now() - (ig.refreshed || 0) < 20 * 864e5) return;
  const r = await fetch(`https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token=${encodeURIComponent(ig.token)}`);
  const j = await r.json().catch(() => ({}));
  if (j.access_token) await env.KV.put("auth:ig", JSON.stringify({ ...ig, token: j.access_token, refreshed: Date.now() }));
}

// ------------------------------------------------------------------ bot (GitHub Actions) routes
export async function socialBotApi(action, request, env) {
  const cfg = (await env.KV.get("settings:autopost", "json")) || { instagram: true, youtube: true };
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
