// Song search on top of the "Kuyruk" tab: was a song posted before, is it in the queue,
// or is it only uploaded? Read-only: it never changes the queue or the songs.
import { stampDate } from "./performance.js";

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

/** Posted videos, newest first. Test videos (never posted) are left out. */
export function publishedSongs(history) {
  return (history || []).filter((h) => h.track && (h.posts?.youtube || h.posts?.instagram)).map((h) => ({
    song: h.track, part: h.episode || null, time: stampDate(h.time)?.toISOString() || null, youtube: h.posts.youtube || null,
  })).reverse();
}

export async function searchApi(path, request, env) {
  if (path !== "published" || request.method !== "GET") return null;
  const history = (await env.KV.get("state:history.json", "json")) || [];
  return json({ videos: publishedSongs(history) });
}

export const SEARCH_CARD = String.raw`
    <div class="card">
      <b>🔎 Şarkı ara</b>
      <div class="meta">Şarkı veya sanatçı adı yaz: daha önce yayınlandı mı, sırada mı, gör.</div>
      <input id="sQ" type="search" placeholder="ör. coffee good kid" autocomplete="off" style="margin-top:8px">
      <div id="sOut"></div>
    </div>`;

// String.raw: backslashes reach the browser as written; no backticks or ${ in here.
export const SEARCH_JS = String.raw`
// ---- song search ----
const S_MIN = 2, S_MAX = 20, S_NEAR = 5;
let PUBLISHED = { videos: [] };
const sPlain = (t) => String(t || "").toLowerCase().replace(/ı/g, "i").normalize("NFKD").replace(/[\u0300-\u036f'’]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const sTitle = (song) => song.replace(/\.(mp3|m4a|wav|flac|ogg|opus|aac)$/i, "").replace(/\s*\[[\w-]{11}\]$/, "").trim();
const sWords = (q) => sPlain(q).split(" ").filter((w) => w && w !== "by");

// Every known song once, with where it was found.
function songIndex(published, queue, uploaded) {
  const map = new Map();
  const at = (song) => {
    const title = sTitle(song), key = sPlain(title) || title;
    if (!map.has(key)) map.set(key, { title, key, posted: [], place: 0, uploaded: false });
    return map.get(key);
  };
  published.forEach((v) => at(v.song).posted.push(v));
  uploaded.forEach((s) => { at(s).uploaded = true; });
  queue.forEach((it, i) => { if (it.song) { const e = at(it.song); e.place = e.place || i + 1; } });
  return [...map.values()];
}
// { exact, list }: songs holding every typed word, else the ones sharing at least half of them.
function findSongs(query, index) {
  const words = sWords(query);
  if (words.join("").length < S_MIN) return null;
  const hits = (e) => words.filter((w) => e.key.includes(w)).length;
  const order = (a, b) => (a.place || 9999) - (b.place || 9999) || b.posted.length - a.posted.length || a.title.localeCompare(b.title);
  const list = index.filter((e) => hits(e) === words.length).sort(order);
  if (list.length) return { exact: true, list };
  const long = words.filter((w) => w.length > 2);
  const near = index.map((e) => ({ e, n: long.filter((w) => e.key.includes(w)).length })).filter((x) => x.n && x.n * 2 >= long.length);
  return { exact: false, list: near.sort((a, b) => b.n - a.n).slice(0, S_NEAR).map((x) => x.e) };
}
function songStatus(e) {
  const rows = e.posted.map((v) => "✅ <b>Yayınlandı</b>" + (v.part ? " · Part " + Number(v.part) : "") +
    (v.time ? " · " + new Date(v.time).toLocaleDateString("tr-TR", { day: "numeric", month: "long" }) : "") +
    (/^[\w-]{11}$/.test(v.youtube || "") ? ' · <a href="https://youtube.com/shorts/' + v.youtube + '" target="_blank" rel="noopener">videoyu aç</a>' : ""));
  if (e.place) rows.push("⭐ <b>Kuyrukta</b> · " + e.place + ". sırada");
  else if (e.uploaded) rows.push("🎵 Yüklü ama kuyrukta değil");
  if (!e.posted.length) rows.push("Daha önce yayınlanmadı");
  return rows.join("<br>");
}
function renderSearch() {
  const found = findSongs($("#sQ").value, songIndex(PUBLISHED.videos, QUEUE, SONGS));
  if (!found) { $("#sOut").innerHTML = ""; return; }
  const shown = found.list.slice(0, S_MAX);
  const note = found.exact ? "" : shown.length ? "Bu ad bulunamadı. Benzeyenler:" : "❌ Bu şarkı ne yayınlanmış, ne kuyrukta, ne de yüklü.";
  $("#sOut").innerHTML = (note ? '<div class="meta warn" style="margin-top:10px">' + note + "</div>" : "") +
    (shown.length ? '<div class="list">' + shown.map((e) => "<div><span>" + esc(e.title) + '<br><small class="meta">' + songStatus(e) + "</small></span></div>").join("") + "</div>" : "") +
    (found.list.length > shown.length ? '<div class="meta">+' + (found.list.length - shown.length) + " şarkı daha var, adı biraz daha uzun yaz.</div>" : "");
}
async function loadPublished() {
  PUBLISHED = await api("published");
  renderSearch();
}
$("#sQ").oninput = renderSearch;
`;
