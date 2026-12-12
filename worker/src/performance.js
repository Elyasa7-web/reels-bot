// "Performans" tab: which song / theme / shape / hour brought how many views.
// Instagram numbers come from history.json (refreshed by stats.py before every video),
// YouTube numbers and block warnings are read live.
import { ytAccessToken } from "./social.js";

const YT_BATCH = 50;                 // videos.list limit per call
const MIN_AGE_H = 20;                // same as stats.py: too early to judge before this
const GROUPS = ["hour", "theme", "shape", "mode", "balls", "trail", "hook"];
const H = 3600e3;

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

/** history stamp "2026-12-12_085112" (UTC) -> Date */
export function stampDate(stamp) {
  const m = /^(\d{4})-(\d\d)-(\d\d)_(\d\d)(\d\d)(\d\d)$/.exec(stamp || "");
  return m ? new Date(Date.UTC(m[1], m[2] - 1, m[3], m[4], m[5], m[6])) : null;
}

/** The panel time that started this video (a render starts minutes after it), else "HH:00". */
export function slotOf(date, times) {
  const ist = new Date(date.getTime() + 3 * H);
  const mins = ist.getUTCHours() * 60 + ist.getUTCMinutes();
  const hit = times.find((t) => { const [h, m] = t.split(":").map(Number); const late = mins - (h * 60 + m); return late >= 0 && late <= 45; });
  return hit || String(ist.getUTCHours()).padStart(2, "0") + ":00";
}

export function youtubeWarning(item) {
  if (!item) return "YouTube'da bulunamadı (silinmiş veya kaldırılmış)";
  const st = item.status || {}, region = item.contentDetails?.regionRestriction;
  if (st.uploadStatus === "rejected") return "YouTube reddetti: " + (st.rejectionReason === "copyright" ? "telif hakkı" : st.rejectionReason || "?");
  if (st.uploadStatus === "failed") return "YouTube işleyemedi: " + (st.failureReason || "?");
  if (region?.blocked?.length) return `${region.blocked.length} ülkede engelli`;
  if (region?.allowed) return region.allowed.length ? `Sadece ${region.allowed.length} ülkede açık` : "Tüm ülkelerde engelli";
  if (st.privacyStatus && st.privacyStatus !== "public") return "Herkese açık değil: " + st.privacyStatus;
  return null;
}

/** `yt` = Map(video id -> videos.list item), or null when YouTube could not be read. */
export function buildPerformance(history, yt, times, now = Date.now()) {
  const videos = history.filter((h) => h.posts?.youtube || h.posts?.instagram).map((h) => {
    const date = stampDate(h.time), st = h.stats || {}, id = h.posts.youtube;
    const item = yt && id ? yt.get(id) : null;
    const ytViews = item ? Number(item.statistics?.viewCount || 0) : st.yt_views ?? null;
    const igViews = st.ig_views ?? null;
    return {
      song: h.track.replace(/\.\w{2,4}$/, ""), part: h.episode || null, time: date?.toISOString() || null,
      hour: date ? slotOf(date, times) : null, young: !date || now - date.getTime() < MIN_AGE_H * H,
      youtube: ytViews, instagram: igViews, views: (ytViews || 0) + (igViews || 0),
      likes: Number(item?.statistics?.likeCount || st.yt_likes || 0) + (st.ig_likes || 0),
      shares: (st.ig_shares || 0) + (st.ig_saved || 0),
      url: id ? `https://youtube.com/shorts/${id}` : null, warning: yt && id ? youtubeWarning(item) : null,
      theme: h.theme, shape: h.shape, mode: h.mode, balls: h.balls, trail: h.trail, hook: h.hook,
    };
  }).reverse();
  const judged = videos.filter((v) => !v.young);
  const groups = Object.fromEntries(GROUPS.map((g) => {
    const by = new Map();
    for (const v of judged) if (v[g]) by.set(v[g], [...(by.get(v[g]) || []), v.views]);
    return [g, [...by].map(([name, all]) => ({ name, count: all.length, avg: Math.round(all.reduce((a, b) => a + b, 0) / all.length) }))
      .sort((a, b) => b.avg - a.avg)];
  }));
  const sum = (k) => videos.reduce((n, v) => n + (v[k] || 0), 0);
  return { totals: { videos: videos.length, judged: judged.length, views: sum("views"), youtube: sum("youtube"), instagram: sum("instagram") }, groups, videos };
}

async function youtubeItems(env, ids) {
  const { token, error } = await ytAccessToken(env);
  if (!token) return { items: null, error };
  const items = new Map();
  for (let i = 0; i < ids.length; i += YT_BATCH) {
    const r = await fetch(`https://www.googleapis.com/youtube/v3/videos?part=statistics,status,contentDetails&maxResults=${YT_BATCH}&id=${ids.slice(i, i + YT_BATCH).join(",")}`,
      { headers: { authorization: `Bearer ${token}` } });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) return { items: null, error: j.error?.message || `HTTP ${r.status}` };
    for (const v of j.items || []) items.set(v.id, v);
  }
  return { items };
}

export async function performanceApi(path, request, env, times) {
  if (path !== "performance" || request.method !== "GET") return null;
  const history = (await env.KV.get("state:history.json", "json")) || [];
  const ids = history.map((h) => h.posts?.youtube).filter(Boolean);
  const { items, error } = await youtubeItems(env, ids);
  return json({ ...buildPerformance(history, items, times), youtubeError: error || null });
}
