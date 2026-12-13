// KARAR HATTI bot: a Turkish picture story whose next episode is chosen by the comments.
// Own Cloudflare Worker, own memory, own Instagram account and YouTube channel. Shares only code (login,
// GitHub, Instagram) with the music bot in ../worker. No timer: the owner starts everything.
import { botAuthorized, getAuth, json, login, serveAsset, validSession } from "../../worker/src/core.js";
import { socialBotApi, socialPanelApi } from "../../worker/src/social.js";
import { aiBotApi, voiceUsage } from "./ai.js";
import { PANEL_HTML } from "./panel.js";
import { ID, serveCover, storyBotApi, storyPanelApi } from "./story.js";

const SOCIAL_BOT = /^social\/(ig-(create|status|publish|comment)|yt-token)$/;
const SOCIAL_PANEL = /^oauth\/(instagram|youtube)\/(start|callback)$/;

/** First "connect" click: the app details come from the music bot (its logins do not). */
async function shareApp(env, path) {
  const [key, names] = path.includes("youtube") ? ["auth:yt", ["clientId", "clientSecret"]] : ["auth:ig", ["appId", "appSecret", "configId"]];
  if ((await env.KV.get(key, "json"))?.[names[0]]) return;
  const app = (await env.AUTH_KV.get(key, "json")) || {};
  if (names.every((n) => app[n])) await env.KV.put(key, JSON.stringify(Object.fromEntries(names.map((n) => [n, app[n]]))));
}

async function saveVoiceKey(request, env) {
  const { key } = await request.json().catch(() => ({}));
  if (!/^[\w-]{20,200}$/.test(key || "")) return json({ error: "Anahtar geçersiz görünüyor" }, 400);
  const usage = await voiceUsage(env, key);
  if (usage.status === 401 && !/missing_permissions/.test(usage.error)) return json({ error: "ElevenLabs bu anahtarı kabul etmedi" }, 400);
  await env.KV.put("auth:elevenlabs_key", key);
  return json({ ok: true });
}

async function panelApi(request, env, url) {
  const path = url.pathname.slice("/api/".length), id = url.searchParams.get("id") || "";
  if (path === "connections" && request.method === "GET") {
    const [ig, yt] = await Promise.all([env.KV.get("auth:ig", "json"), env.KV.get("auth:yt", "json")]);
    return json({ instagram: ig?.token ? ig.username || "bağlı" : null, youtube: yt?.refresh ? yt.channel || "bağlı" : null, voice: await voiceUsage(env) });
  }
  if (path === "voice-key" && request.method === "POST") return saveVoiceKey(request, env);
  if (path === "asset" && /^\d+$/.test(id)) return serveAsset(request, env, id, url.searchParams.get("dl") === "1");
  if (SOCIAL_PANEL.test(path)) {
    await shareApp(env, path);
    return socialPanelApi(path, request, env, url);
  }
  return (await storyPanelApi(path, request, env, url)) || json({ error: "not found" }, 404);
}

async function botApi(request, env, url) {
  if (!(await botAuthorized(request, env))) return json({ error: "unauthorized" }, 401);
  const action = url.pathname.slice("/api/bot/".length);
  return (await storyBotApi(action, request, env, url))
    || (await aiBotApi(action, request, env))
    || (SOCIAL_BOT.test(action) && (await socialBotApi(action, request, env)))
    || json({ error: "unknown action" }, 404);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/") return new Response(PANEL_HTML, { headers: { "content-type": "text/html; charset=utf-8" } });
      const pub = url.pathname.match(/^\/pub\/v\/(\d+)\.mp4$/);        // Instagram fetches the video here
      if (pub) return await serveAsset(request, env, pub[1], false);
      const cover = url.pathname.match(/^\/pub\/c\/(\w+)\.jpg$/);
      if (cover && ID.test(cover[1])) return await serveCover(env, cover[1]);
      if (url.pathname.startsWith("/api/bot/")) return await botApi(request, env, url);
      if (url.pathname === "/api/login") return await login(request, env);
      if (url.pathname === "/api/setup/status") return json({ passwordSet: Boolean(await getAuth(env)) });
      if (!url.pathname.startsWith("/api/")) return new Response("Not found", { status: 404 });
      if (!(await validSession(request, env))) return json({ error: "Giriş gerekli" }, 401);
      return await panelApi(request, env, url);
    } catch (err) {
      console.error(err);
      return json({ error: "Sunucu hatası" }, 500);
    }
  },
};
