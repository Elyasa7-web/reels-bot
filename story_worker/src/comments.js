// The comments under an episode, from Instagram and YouTube together.
import { IG_GRAPH, ytAccessToken } from "../../worker/src/social.js";

const PAGES = 20, YT_API = "https://www.googleapis.com/youtube/v3";

async function getJson(url, token) {
  const r = await fetch(url, { headers: { authorization: `Bearer ${token}` } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error?.message || `HTTP ${r.status}`);
  return j;
}

async function fromInstagram(env, mediaId) {
  const ig = await env.KV.get("auth:ig", "json");
  if (!ig?.token) throw new Error("bağlı değil");
  const out = [];
  let url = `${IG_GRAPH}/${mediaId}/comments?fields=id,text,username,timestamp&limit=50`;
  for (let i = 0; i < PAGES && url; i++) {
    const j = await getJson(url, ig.token);
    out.push(...(j.data || []).filter((c) => c.username !== ig.username)
      .map((c) => ({ id: c.id, user: c.username || "", text: c.text || "", at: c.timestamp })));
    url = j.paging?.next || null;
  }
  return out;
}

async function fromYouTube(env, videoId) {
  const { token, error } = await ytAccessToken(env);
  if (!token) throw new Error(error);
  const { channelId } = await env.KV.get("auth:yt", "json"), out = [];
  for (let i = 0, page = ""; i < PAGES && page !== null; i++) {
    const j = await getJson(`${YT_API}/commentThreads?part=snippet&textFormat=plainText&maxResults=100&videoId=${videoId}${page && `&pageToken=${page}`}`, token);
    for (const { id, snippet } of j.items || []) {
      const s = snippet.topLevelComment.snippet;
      if (s.authorChannelId?.value !== channelId) out.push({ id, user: s.authorDisplayName || "", text: s.textDisplay || "", at: s.publishedAt });
    }
    page = j.nextPageToken || null;
  }
  return out;
}

/** {comments, errors}: one place that doesn't answer must not hide the votes of the other. */
export async function readComments(env, ep) {
  const places = [["Instagram", ep.media_id, fromInstagram], ["YouTube", ep.youtube_id, fromYouTube]].filter(([, id]) => id);
  const read = await Promise.allSettled(places.map(([, id, load]) => load(env, id)));
  return {
    // the same name on both places can be two people
    comments: read.flatMap((r, i) => (r.value || []).map((c) => ({ ...c, place: places[i][0], who: c.user && `${places[i][0]}:${c.user}` }))),
    errors: read.flatMap((r, i) => (r.status === "rejected" ? [`${places[i][0]}: ${r.reason.message}`] : [])),
    all: places.length,
  };
}
