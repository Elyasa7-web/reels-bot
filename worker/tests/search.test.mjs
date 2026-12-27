// The song search of the queue tab: posted, queued, only uploaded or unknown.
import assert from "node:assert/strict";
import { test } from "node:test";
import { publishedSongs, SEARCH_JS, searchApi } from "../src/search.js";

const { songIndex, findSongs, songStatus } = new Function("$", SEARCH_JS + "; return { songIndex, findSongs, songStatus };")(() => ({}));
const HISTORY = [
  { track: "Test.mp3", time: "2026-12-01_100000" },
  { track: "Good Kid - Mimis Delivery Service (Official Video).mp3", time: "2026-12-25_103258", episode: 58, posts: { youtube: "BRUyvfVoCos" } },
  { track: "Sayo-Nara [mLLlpSMnGiI].mp3", time: "2026-12-19_103258", episode: 40, posts: { instagram: "123456" } },
];
const index = songIndex(publishedSongs(HISTORY), [{ song: "Kyle - iSpy.mp3" }, { song: "Sayo-Nara.mp3" }],
  ["Kyle - iSpy.mp3", "Sayo-Nara.mp3", "Şıkıdım - Tarkan.mp3"]);
const status = (q) => { const f = findSongs(q, index); return f && f.exact ? f.list.map(songStatus).join() : f; };

test("only posted videos count as published", async () => {
  assert.deepEqual(publishedSongs(HISTORY).map((v) => v.part), [40, 58]);
  const env = { KV: { get: async () => HISTORY } };
  assert.equal((await (await searchApi("published", new Request("https://x/"), env)).json()).videos.length, 2);
  assert.equal(await searchApi("queue", new Request("https://x/"), env), null);
});

test("a posted song shows its part and link", () => {
  for (const q of ["mimi's delivery", "good kid", "MIMIS", "delivery service by good kid"]) assert.match(status(q), /Yayınlandı.*Part 58.*25 Aralık.*BRUyvfVoCos/, q);
});

test("queued, posted twice over and uploaded-only songs", () => {
  assert.match(status("ispy"), /Kuyrukta.*1\. sırada.*Daha önce yayınlanmadı/);
  assert.match(status("sayo nara"), /Part 40.*Kuyrukta.*2\. sırada/);              // same song under two file names
  assert.match(status("sikidim"), /Yüklü ama kuyrukta değil.*Daha önce yayınlanmadı/);
});

test("unknown songs are not found, near names are offered", () => {
  assert.deepEqual(findSongs("golden hour", index), { exact: false, list: [] });
  assert.equal(findSongs("mimis delivery servise", index).list.length, 1);
  assert.equal(findSongs(" ", index), null);
});
