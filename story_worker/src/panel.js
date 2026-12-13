// Phone panel of the story bot. String.raw: no backticks or ${ inside.
export const PANEL_HTML = String.raw`<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Karar Hattı</title><meta name="robots" content="noindex">
<style>
:root{--bg:#070b12;--card:#101824;--line:#26364f;--ink:#f4efe4;--mute:#9fabbc;--amber:#f2a33a;--teal:#8fe0da;--bad:#ff8a7c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:640px;margin:0 auto;padding:18px 16px 60px}h1{font-size:24px;margin:6px 0 2px}h2{font-size:18px;margin:0 0 6px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin-top:14px}.mute{color:var(--mute);font-size:14px}
button,.btn{font:inherit;font-weight:600;border:1px solid var(--line);background:#1a2536;color:var(--ink);border-radius:10px;padding:11px 16px;cursor:pointer;text-decoration:none;display:inline-block;min-height:44px}
button.go{background:var(--amber);border-color:var(--amber);color:#150c02}button.big{width:100%;font-size:18px;padding:14px}button.bad{color:var(--bad)}button:disabled{opacity:.45;cursor:default}
button:focus-visible,input:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid var(--teal);outline-offset:2px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:12px}video{width:100%;max-height:70vh;border-radius:10px;background:#000;margin-top:10px}
input{font:inherit;background:#0a111b;color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:10px 12px;min-height:44px;flex:1;min-width:0}
.err{color:var(--bad)}.ok{color:var(--teal)}pre{white-space:pre-wrap;font:inherit;font-size:14px;color:var(--mute);margin:10px 0 0}
.vote{display:grid;grid-template-columns:minmax(64px,auto) 1fr auto;gap:10px;align-items:center;margin-top:10px}.vote i{display:block;height:14px;border-radius:4px;min-width:3px}
.c{padding:8px 0;border-top:1px solid var(--line);font-size:14px;overflow-wrap:anywhere}.tag{font-size:12px;font-weight:700;border-radius:5px;padding:1px 7px;margin-left:6px;color:#0a0f16}
.ep{display:flex;justify-content:space-between;gap:10px;padding:10px 0;border-top:1px solid var(--line)}summary{cursor:pointer;margin-top:14px;min-height:30px}.hide{display:none}
.say{border-top:1px solid var(--line);margin-top:14px;padding-top:12px}.say pre{max-height:180px;overflow:auto;background:#0a111b;border:1px solid var(--line);border-radius:10px;padding:10px 12px}
ol{margin:8px 0 0;padding-left:22px;font-size:14px;color:var(--mute)}a{color:var(--teal)}.cover{width:96px;border-radius:8px;float:right;margin:0 0 8px 12px}
.pick{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}
</style></head><body><main>
<h1>Karar Hattı</h1><div class="mute" id="season">Kararı seyirci verir, bot devamını çeker.</div>
<form id="login" class="card hide"><h2>Giriş</h2><div class="mute">Şifre, müzik botunun paneliyle aynı.</div>
<div class="row"><input id="pw" type="password" autocomplete="current-password" aria-label="Şifre"><button class="go">Gir</button></div></form>
<div id="app" class="hide">
<div class="card"><h2>Durum</h2><div id="status"></div><div class="row"><button id="reload">Yenile</button></div></div>
<div id="record"></div>
<div id="ready"></div>
<div id="decide"></div>
<div class="card"><h2>Bağlantılar</h2>
<div id="ig"></div><div class="row"><a class="btn" id="igGo" href="/api/oauth/instagram/start">Instagram'ı bağla</a></div>
<div id="yt" style="margin-top:18px"></div><div class="row"><a class="btn" id="ytGo" href="/api/oauth/youtube/start">YouTube'u bağla</a></div>
<div id="voice" style="margin-top:18px"></div><div class="row"><input id="key" type="password" autocomplete="off" placeholder="ElevenLabs anahtarı" aria-label="ElevenLabs anahtarı"><button id="saveKey">Kaydet</button></div></div>
<div class="card"><h2>Bölümler</h2><div id="list"></div></div>
</div></main><script>
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
async function api(path, body) {
  const r = await fetch("/api/" + path, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : {});
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "login") { $("#login").classList.remove("hide"); $("#app").classList.add("hide"); }
  if (!r.ok) throw new Error(j.error || "Hata " + r.status);
  return j;
}
const when = (s) => new Date(s).toLocaleString("tr-TR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
const color = (choices, c) => (c === choices[0] ? "var(--teal)" : "var(--amber)");
let D = null;
const PLACE = { instagram: "Instagram", youtube: "YouTube" };
const names = (list) => list.map((p) => PLACE[p]).join(" ve ") || "Instagram ve YouTube";
async function act(btn, work) {
  btn.disabled = true;
  try { await work(); await load(); } catch (e) { alert(e.message); btn.disabled = false; return; }
  if (btn.isConnected && !D.busy) btn.disabled = false;
}

// ---- the finished video and the share button ----
function showReady(ep) {
  const box = $("#ready"), mark = ep ? ep.id + ep.created + D.busy + D.places : "";
  if (box.dataset.mark === mark) return;             // don't restart a playing video
  box.dataset.mark = mark;
  if (!ep) { box.innerHTML = ""; return; }
  const off = D.busy ? " disabled" : "";
  box.innerHTML = '<div class="card"><h2>' + ep.n + ". bölüm hazır: " + esc(ep.title) + '</h2><div class="mute">İzle. Beğendiysen Paylaş\'a bas, ' + names(D.places) + ' hesabında herkese açık yayınlanır. Basmadan paylaşılmaz. Kapak ve açıklama da birlikte gider.</div>' +
    '<video controls playsinline preload="metadata" src="/api/asset?id=' + Number(ep.asset) + '"></video><div class="row"><button class="go big" id="share"' + off + ">Paylaş</button></div>" +
    '<h2 style="margin-top:18px">Kapak ve açıklama</h2><img class="cover" alt="Kapak resmi" src="/pub/c/' + esc(ep.id) + ".jpg?" + esc(ep.created) + '"><pre>' + esc(ep.caption) + '</pre><div class="row"><a class="btn" href="/api/asset?dl=1&id=' + Number(ep.asset) + '">Videoyu indir</a><button class="bad" id="del"' + off + ">Sil</button></div></div>";
  $("#share").onclick = (e) => { if (confirm(ep.n + ". bölüm paylaşılsın mı? Yer: " + names(D.places))) act(e.target, () => api("story/share", { id: ep.id })); };
  $("#del").onclick = (e) => { if (confirm("Bu bölüm silinsin mi?")) act(e.target, () => api("story/delete", { id: ep.id })); };
}

// ---- the recordings the owner makes on elevenlabs.io ----
function showRecord(ep) {
  const box = $("#record"), mark = ep ? JSON.stringify([ep.id, ep.created, ep.scripts, D.busy]) : "";
  if (box.dataset.mark === mark) return;             // don't lose a chosen file
  box.dataset.mark = mark;
  if (!ep) { box.innerHTML = ""; return; }
  const off = D.busy ? " disabled" : "";
  box.innerHTML = '<div class="card"><h2>' + ep.n + ". bölüm yazıldı: " + esc(ep.title) + '</h2><div class="mute">Şimdi sesi sen yapıyorsun:</div><ol><li>Metni kopyala.</li><li><a href="https://elevenlabs.io/app/speech-synthesis/text-to-speech" target="_blank" rel="noopener">ElevenLabs\'i aç</a>, yazan sesi ve "Eleven v4" modelini seç, metni yapıştır.</li><li>Oluştur, MP3 olarak indir, buraya yükle.</li></ol>' +
    ep.scripts.map((s, i) => '<div class="say"><b>' + (s.who === "n" ? "Anlatıcı" : esc(s.who)) + "</b> " + (s.uploaded ? '<span class="ok">Yüklendi ✓</span>' : "") + '<div class="mute">Ses: ' + esc(s.voice) + " · " + s.text.length + " harf</div><pre>" + esc(s.text) + '</pre><div class="row"><button data-copy="' + i + '">Metni kopyala</button><label class="btn">' + (s.uploaded ? "Değiştir" : "Sesi yükle") + '<input type="file" accept="audio/mpeg,.mp3" class="hide" data-file="' + esc(s.who) + '"' + off + "></label></div></div>").join("") +
    '<div class="row"><button class="go big" id="film"' + (D.busy || !ep.scripts.every((s) => s.uploaded) ? " disabled" : "") + '>Videoyu hazırla</button></div><div class="row"><button class="bad" id="drop"' + off + ">Bölümü sil</button></div></div>";
  box.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = async () => { await navigator.clipboard.writeText(ep.scripts[b.dataset.copy].text); b.textContent = "Kopyalandı ✓"; }));
  box.querySelectorAll("[data-file]").forEach((f) => (f.onchange = () => act(f, async () => {
    const r = await fetch("/api/story/audio?id=" + ep.id + "&who=" + encodeURIComponent(f.dataset.file), { method: "POST", body: f.files[0] });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Yüklenemedi");
  })));
  $("#film").onclick = (e) => act(e.target, () => api("story/film", { id: ep.id }));
  $("#drop").onclick = (e) => { if (confirm("Bu bölüm silinsin mi?")) act(e.target, () => api("story/delete", { id: ep.id })); };
}

// ---- votes, comments and the decision ----
function showDecision() {
  const box = $("#decide"), ep = D.last;
  if (!ep) {
    box.innerHTML = D.ready || D.toRecord ? "" : '<div class="card"><h2>1. bölüm</h2><div class="mute">Seri buradan başlar. Yaklaşık 30 dakika sürer.</div><div class="row"><button class="go big" data-make=""' + (D.busy ? " disabled" : "") + ">1. bölümü hazırla</button></div></div>";
  } else {
    const votes = D.votes || {}, total = ep.choices.reduce((t, c) => t + (votes[c] || 0), 0);
    const bars = ep.choices.map((c) => '<div class="vote"><b>' + esc(c) + '</b><i style="background:' + color(ep.choices, c) + ";width:" + (total ? (100 * (votes[c] || 0)) / total : 0) + '%"></i><span>' + (votes[c] || 0) + " oy</span></div>").join("");
    const comments = (D.comments || []).map((c) => '<div class="c"><b>' + esc(c.user) + '</b> <span class="mute">' + esc(c.place) + "</span>" + (c.vote ? '<span class="tag" style="background:' + color(ep.choices, c.vote) + '">' + esc(c.vote) + "</span>" : "") + "<br>" + esc(c.text) + "</div>").join("");
    const more = D.missing.length ? '<div class="row"><button class="go" id="more"' + (D.busy ? " disabled" : "") + ">" + names(D.missing) + " hesabında da paylaş</button></div>" : "";
    const next = D.ready || D.toRecord ? '<div class="mute" style="margin-top:12px">Yeni karar için önce bekleyen bölümü paylaş ya da sil.</div>' :
      '<h2 style="margin-top:18px">Kararı nasıl verdiler?</h2><div class="mute">Seçtiğin karara göre ' + (ep.n + 1) + '. bölüm hazırlanır. Yaklaşık 30 dakika sürer. Sen Paylaş demeden yayınlanmaz.</div><div class="pick">' +
      ep.choices.map((c) => '<button class="go" style="background:' + color(ep.choices, c) + ";border-color:" + color(ep.choices, c) + '" data-make="' + esc(c) + '"' + (D.busy ? " disabled" : "") + ">" + esc(c) + " ile devam et</button>").join("") + "</div>";
    box.innerHTML = '<div class="card"><h2>' + ep.n + ". bölüm: seyirci ne diyor?</h2>" + (D.voteError ? '<div class="err">Yorumlar okunamadı: ' + esc(D.voteError) + "</div>" : bars + '<div class="mute" style="margin-top:8px">' + (total ? "Kişi başına bir oy sayılır." : "Henüz oy yok.") + "</div>" + (D.voteWarning ? '<div class="err">Eksik olabilir. ' + esc(D.voteWarning) + "</div>" : "")) + more + next +
      (comments ? "<details" + (box.querySelector("details[open]") ? " open" : "") + "><summary>Yorumları oku (" + D.comments.length + ")</summary>" + comments + "</details>" : "") + "</div>";
  }
  if ($("#more")) $("#more").onclick = (e) => { if (confirm(ep.n + ". bölüm paylaşılsın mı? Yer: " + names(D.missing))) act(e.target, () => api("story/share", { id: ep.id })); };
  box.querySelectorAll("[data-make]").forEach((b) => (b.onclick = (e) => {
    const c = b.dataset.make;
    if (!c || confirm("Karar " + c + " olsun ve yeni bölüm hazırlansın mı?")) act(e.target, () => api("story/make", { choice: c }));
  }));
}

async function load() {
  D = await api("story");
  $("#login").classList.add("hide"); $("#app").classList.remove("hide");
  if (D.season) $("#season").textContent = D.season.n + ". sezon: " + D.season.title;
  $("#status").innerHTML = D.status ? '<div class="' + (D.status.error ? "err" : "") + '">' + esc(D.status.text) + '</div><div class="mute">' + when(D.status.at) + "</div>" : "Henüz bölüm yapılmadı.";
  showRecord(D.toRecord); showReady(D.ready); showDecision();
  $("#list").innerHTML = D.episodes.map((e) => '<div class="ep"><span>' + e.n + ". " + esc(e.title) + '</span><span class="mute">' + (e.status === "voice" ? "ses bekliyor" : e.status === "ready" ? "paylaşılmadı" : e.result ? "karar: " + esc(e.result.winner) : "yayında") + "</span></div>").join("") || '<div class="mute">Henüz yok.</div>';
}
async function connections() {
  const c = await api("connections"), v = c.voice;
  $("#ig").innerHTML = c.instagram ? '<span class="ok">Instagram bağlı: @' + esc(c.instagram) + "</span>" : "Instagram bağlı değil.";
  $("#igGo").textContent = c.instagram ? "Başka hesap bağla" : "Instagram'ı bağla";
  $("#yt").innerHTML = c.youtube ? '<span class="ok">YouTube bağlı: ' + esc(c.youtube) + "</span>" : "YouTube bağlı değil.";
  $("#ytGo").textContent = c.youtube ? "Yeniden bağla" : "YouTube'u bağla";
  $("#voice").innerHTML = !v.set ? "Ses: sen yüklüyorsun. ElevenLabs aboneliği alırsan anahtarı buraya ekle, bot sesi kendisi yapar." : '<span class="ok">Ses bağlı.</span> ' + (v.left == null ? "" : '<span class="mute">Bu ay kalan: ' + v.left.toLocaleString("tr-TR") + " harf, yaklaşık " + Math.floor(v.left / 1250) + " bölüm." + (v.tier === "free" ? " Ücretsiz plan, para kazanılan videoda kullanılamaz." : "") + "</span>");
}
$("#login").onsubmit = async (e) => { e.preventDefault(); try { await api("login", { password: $("#pw").value }); $("#pw").value = ""; boot(); } catch (x) { alert(x.message); } };
$("#reload").onclick = (e) => act(e.target, connections);
$("#saveKey").onclick = (e) => act(e.target, async () => { await api("voice-key", { key: $("#key").value.trim() }); $("#key").value = ""; await connections(); e.target.disabled = false; });
async function boot() { try { await load(); await connections(); } catch (e) { if ($("#login").classList.contains("hide")) alert(e.message); } }
boot(); setInterval(() => { if (!$("#app").classList.contains("hide") && !document.hidden) load().catch(() => {}); }, 60000);
</script></body></html>`;
