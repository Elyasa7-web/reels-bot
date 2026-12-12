// 10-second preview of the next video. It runs in its own workflow (preview.yml), so it
// never waits in, or pushes a daily run out of, the production queue.
const KEEP_S = 7 * 86400;
const KV_LAG_MS = 3 * 60e3;
const MAX_BYTES = 20 * 1024 * 1024;
const WORKFLOW = "preview.yml";
const ID = /^\d{4}-\d\d-\d\d_\d{6}$/;

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

/** "bytes=a-b" -> [start, end] inside `size`, or null (phones need ranges to play video). */
export function parseRange(header, size) {
  const m = /^bytes=(\d*)-(\d*)$/.exec(header || "");
  if (!m || (!m[1] && !m[2])) return null;
  const start = m[1] ? Number(m[1]) : Math.max(0, size - Number(m[2]));
  const end = m[1] && m[2] ? Math.min(Number(m[2]), size - 1) : size - 1;
  return start <= end && start < size ? [start, end] : null;
}

/** Is a newer preview still on its way? KV can show a fresh write up to a minute late,
 *  so a run that just succeeded counts as busy until its own clip is visible. */
export function previewPending(meta, run, now = Date.now()) {
  if (!run) return false;
  if (run.status !== "completed") return true;
  if (run.conclusion !== "success" || now - Date.parse(run.updated_at) > KV_LAG_MS) return false;
  const started = run.created_at.slice(0, 19).replace("T", "_").replace(/:/g, "");
  return !meta || meta.id < started;
}

async function serveVideo(request, env, id) {
  const buf = ID.test(id || "") && (await env.KV.get(`preview:video:${id}`, "arrayBuffer"));
  if (!buf) return json({ error: "Önizleme bulunamadı" }, 404);
  const headers = { "content-type": "video/mp4", "accept-ranges": "bytes", "cache-control": "private, max-age=3600" };
  const range = parseRange(request.headers.get("range"), buf.byteLength);
  if (!range) return new Response(buf, { headers });
  const [a, b] = range;
  return new Response(buf.slice(a, b + 1), { status: 206, headers: { ...headers, "content-range": `bytes ${a}-${b}/${buf.byteLength}` } });
}

export async function previewPanelApi(path, request, env, url, github) {
  if (path === "preview-video" && request.method === "GET") return serveVideo(request, env, url.searchParams.get("id"));
  if (path === "preview" && request.method === "GET") {
    const [meta, res] = await Promise.all([
      env.KV.get("preview:meta", "json"), github(env, `/actions/workflows/${WORKFLOW}/runs?per_page=1`),
    ]);
    const run = res.ok ? (await res.json()).workflow_runs?.[0] : null;
    return json({ meta, pending: previewPending(meta, run), run: run && { status: run.status, conclusion: run.conclusion, created: run.created_at, url: run.html_url } });
  }
  if (path === "preview" && request.method === "POST") {
    const b = await request.json().catch(() => ({}));
    const line = String(b.line || "").replace(/[\r\n]+/g, " ").trim().slice(0, 500);
    const res = await github(env, `/actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST", body: JSON.stringify({ ref: "main", inputs: { line } }),
    });
    return res.ok ? json({ ok: true }) : json({ error: `GitHub: ${res.status}` }, 502);
  }
  return null;
}

export async function previewBotApi(action, request, env, url) {
  if (action !== "preview-video" && action !== "preview") return null;
  if (request.method !== "PUT") return null;
  if (action === "preview-video") {
    const id = url.searchParams.get("id");
    const buf = await request.arrayBuffer();
    if (!ID.test(id || "") || !buf.byteLength || buf.byteLength > MAX_BYTES) return json({ error: "bad preview" }, 400);
    await env.KV.put(`preview:video:${id}`, buf, { expirationTtl: KEEP_S });
    return json({ ok: true });
  }
  const meta = await request.json();
  if (!ID.test(meta.id || "")) return json({ error: "bad id" }, 400);
  await env.KV.put("preview:meta", JSON.stringify(meta), { expirationTtl: KEEP_S });
  return json({ ok: true });
}
