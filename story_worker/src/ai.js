// AI calls for GitHub Actions. The keys stay here: Actions only sends text and gets results.
import { json } from "../../worker/src/core.js";

// models of the Workers AI free plan, best first; the next one is tried when one fails
export const WRITERS = ["@cf/openai/gpt-oss-120b", "@cf/qwen/qwen3.8-27b", "@cf/google/gemma-4-26b-a4b-it"];
const PAINTER = "@cf/black-forest-labs/flux-2-klein-4b";
const EYE = "@cf/google/gemma-4-26b-a4b-it";
const VOICE_API = "https://api.elevenlabs.io/v1";
const SPEECH_MAX = 4000;

export const voiceKey = (env) => env.KV.get("auth:elevenlabs_key");

export function textOf(r) {
  if (typeof r?.response === "string") return r.response;
  if (r?.response) return JSON.stringify(r.response);
  const content = r?.choices?.[0]?.message?.content;
  return content || (r?.output || []).flatMap((o) => o.content || []).map((c) => c.text || "").join("");
}

async function write(env, { messages, temperature, model: only }) {
  const errors = [];
  for (const model of WRITERS.filter((m) => !only || m === only)) {
    try {
      const text = textOf(await env.AI.run(model, { messages, max_tokens: 12000, temperature: temperature ?? 0.8 }));
      if (text.trim()) return json({ text, model });
      errors.push(`${model}: boş cevap`);
    } catch (e) {
      errors.push(`${model}: ${e.message || e}`);
    }
  }
  return json({ error: errors.join(" | ") }, 502);
}

async function paint(request, env) {
  const form = new FormData();
  for (const [k, v] of await request.formData()) form.append(k, v);
  const body = new Response(form);
  const r = await env.AI.run(PAINTER, { multipart: { body: body.body, contentType: body.headers.get("content-type") } });
  return new Response(Uint8Array.from(atob(r.image), (c) => c.charCodeAt(0)), { headers: { "content-type": "image/jpeg" } });
}

/** Looks at a picture and answers a question about it (bad hands, wrong scene). */
async function look(env, { image, question }) {
  const content = [{ type: "text", text: question }, { type: "image_url", image_url: { url: `data:image/jpeg;base64,${image}` } }];
  return json({ text: textOf(await env.AI.run(EYE, { max_tokens: 2000, messages: [{ role: "user", content }] })) });
}

async function speak(env, { text, voice, model, settings }) {
  const key = await voiceKey(env);
  if (!key) return json({ error: "ElevenLabs anahtarı panelde kayıtlı değil" }, 400);
  if (!/^[A-Za-z0-9]{10,40}$/.test(voice || "") || !text || text.length > SPEECH_MAX) return json({ error: "voice/text?" }, 400);
  const r = await fetch(`${VOICE_API}/text-to-speech/${voice}/with-timestamps?output_format=mp3_44100_128`, {
    method: "POST", headers: { "xi-api-key": key, "content-type": "application/json" },
    body: JSON.stringify({ text, model_id: model, voice_settings: settings }),
  });
  if (r.ok) return new Response(r.body, { headers: { "content-type": "application/json" } });
  const j = await r.json().catch(() => ({}));
  return json({ error: `ElevenLabs ${r.status}: ${j.detail?.message || j.detail?.status || "hata"}` }, 502);
}

export async function aiBotApi(action, request, env) {
  if (!action.startsWith("ai/") || request.method !== "POST") return null;
  try {
    if (action === "ai/paint") return await paint(request, env);
    const body = await request.json().catch(() => ({}));
    if (action === "ai/write") return await write(env, body);
    if (action === "ai/look") return await look(env, body);
    if (action === "ai/speak") return await speak(env, body);
  } catch (e) {
    return json({ error: String(e.message || e) }, 502);
  }
  return null;
}

/** Panel: characters left this month. A key limited to speech can't read this, but still works. */
export async function voiceUsage(env, key) {
  const k = key || (await voiceKey(env));
  if (!k) return { set: false };
  const r = await fetch(`${VOICE_API}/user/subscription`, { headers: { "xi-api-key": k } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) return { set: true, status: r.status, error: j.detail?.status || j.detail?.message || `HTTP ${r.status}` };
  return { set: true, tier: j.tier, left: j.character_limit - j.character_count };
}
