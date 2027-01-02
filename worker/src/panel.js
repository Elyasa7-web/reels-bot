// Mobile-first control panel served at "/".
import { EXTRA_CSS, EXTRA_JS, EXTRA_SECTIONS, EXTRA_TABS, PREVIEW_CARD } from "./panel_extra.js";
import { SEARCH_CARD, SEARCH_JS } from "./search.js";

export const PANEL_HTML = /* html */ `<!doctype html>
<html lang="tr"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0b0d14">
<title>Reels Bot</title>
<style>
:root{--bg:#0b0d14;--card:#151926;--line:#262b3d;--text:#eef0f7;--mute:#9aa1b8;--acc:#43e0c0;--acc2:#a774ff;--bad:#ff6b7a}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{position:sticky;top:0;z-index:5;background:rgba(11,13,20,.92);backdrop-filter:blur(10px);border-bottom:1px solid var(--line);padding:12px 16px calc(10px);padding-top:max(12px,env(safe-area-inset-top))}
h1{margin:0 0 10px;font-size:20px;letter-spacing:.2px}h1 span{color:var(--acc)}
nav{display:flex;gap:5px}nav button{flex:1;white-space:nowrap;padding:8px 4px;font-size:13.5px;min-width:0}
main{padding:14px 14px 90px;max-width:720px;margin:0 auto}
button,.btn{appearance:none;border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:12px;padding:10px 14px;font:inherit;font-weight:600;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:44px}
button.on{background:var(--acc);color:#04120e;border-color:var(--acc)}
.primary{background:linear-gradient(135deg,var(--acc),var(--acc2));color:#08101a;border:0}
.danger{color:var(--bad)}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:12px;margin-bottom:14px}
video{width:100%;max-height:70vh;border-radius:12px;background:#000;display:block}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.row>*{flex:1}
.meta{color:var(--mute);font-size:13px;margin-top:8px}
.cap{white-space:pre-wrap;font-size:14px;background:#0f121c;border-radius:10px;padding:10px;margin-top:10px;max-height:150px;overflow:auto}
input,textarea{width:100%;background:#0f121c;color:var(--text);border:1px solid var(--line);border-radius:12px;padding:12px;font:inherit}
textarea{min-height:170px;font-family:ui-monospace,Consolas,monospace;font-size:14px}
label{display:block;color:var(--mute);font-size:13px;margin:10px 0 4px}
.list>div{display:flex;align-items:center;gap:8px;padding:10px 0;border-bottom:1px solid var(--line)}.list>div span{flex:1;word-break:break-word}
.toast{position:fixed;left:50%;bottom:calc(20px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#222842;border:1px solid var(--line);padding:12px 16px;border-radius:12px;display:none;max-width:90vw;z-index:9}
.empty{color:var(--mute);text-align:center;padding:40px 10px}
.hide{display:none}.pill{font-size:12px;padding:2px 8px;border-radius:99px;border:1px solid var(--line)}
progress{width:100%;height:8px;margin-top:8px}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.72);z-index:8;overflow:auto;padding:16px}.modal .card{max-width:520px;margin:20px auto}.who{display:flex;align-items:center;gap:10px}.who img{width:44px;height:44px;border-radius:50%}select{width:100%;background:#0f121c;color:var(--text);border:1px solid var(--line);border-radius:12px;padding:12px;font:inherit}.chk{display:flex;align-items:center;gap:8px;color:var(--text);font-size:15px;margin:8px 0}.chk input{width:auto}.chk.off{opacity:.45}.legal{font-size:13px;color:var(--mute);margin-top:12px}.legal a{color:var(--acc)}
${EXTRA_CSS}
</style></head><body>
<header>
  <h1>Reels <span>Bot</span></h1>
  <nav id="tabs" class="hide">
    <button data-tab="videos" class="on">🎬 Videolar</button>
    <button data-tab="music">🎵 Müzik</button>
    <button data-tab="queue">📋 Kuyruk</button>
    <button data-tab="run">▶️ Üret</button>${EXTRA_TABS}
  </nav>
</header>
<main>
  <div id="inapp" class="card hide" style="border-color:#ffb020">
    <b>⚠️ Bu sayfayı Chrome veya Safari'de aç</b>
    <div class="meta">WhatsApp / Instagram içindeki tarayıcı videoyu telefona <b>kaydetmeye izin vermiyor</b>. Sağ üstteki <b>⋮</b> veya <b>…</b> menüsünden <b>"Tarayıcıda aç"</b> / <b>"Safari'de aç"</b> seç.</div>
  </div>
  <section id="login" class="card hide">
    <div id="firstTime" class="meta hide">👋 İlk kurulum: bu panel için bir şifre belirle (en az 6 karakter). Sonraki girişlerde bu şifreyi kullanacaksın.</div>
    <label for="pw" id="pwLabel">Panel şifresi</label>
    <input id="pw" type="password" autocomplete="current-password">
    <div class="row"><button class="primary" id="loginBtn">Giriş</button></div>
  </section>

  <section id="ghSetup" class="card hide">
    <b>🔗 GitHub bağlantısı (bir kez)</b>
    <div class="meta">Videoları görmek ve üretimi başlatmak için GitHub token'ını buraya yapıştır. Token'ı oluşturduğun sayfada <b>Copy</b> simgesine bas, sonra bu kutuya yapıştır.</div>
    <input id="ghToken" type="password" placeholder="github_pat_..." autocomplete="off">
    <div class="row"><button class="primary" id="ghSave">Kaydet</button></div>
  </section>

  <section id="videos" class="hide"></section>

  <section id="music" class="hide">
    <div class="card">
      <b>Şarkı yükle</b>
      <div class="meta">mp3 / m4a / wav (en fazla 25 MB) — telefondan da seçebilirsin. Dosya adı, videodaki şarkı adı olur.</div>
      <div class="row"><input type="file" id="musicFile" accept="audio/*,.mp3,.m4a,.wav,.flac,.ogg" multiple></div>
      <label class="chk"><input type="checkbox" id="upPrio" checked> Yüklenen şarkılar öncelik sırasına eklensin (istek şarkılar önce çıkar)</label>
      <div class="meta">💻 Bilgisayardan <b>bütün bir klasörü</b> yüklemek için:</div>
      <div class="row"><input type="file" id="musicFolder" webkitdirectory directory multiple></div>
      <progress id="upProg" class="hide" max="100" value="0"></progress>
    </div>
    <div class="card"><b>Şarkılar</b> <span id="songCount" class="pill">…</span><div id="songWarn" class="meta hide" style="color:#ffb020"></div><div id="musicList" class="list"></div></div>
    <div class="card">
      <b>🎬 Otomatik görüntü (Pexels)</b> <span id="pxStatus" class="pill">…</span>
      <div class="meta">Bot, her şarkının türüne ve enerjisine uygun kısa videoları Pexels'ten (ücretsiz, telifsiz) kendisi bulur. Bu videolar <b>sadece top halkaları kırarken</b> halkaların içinde görünür. Anahtarı bir kez yapıştırman yeterli: <a href="https://www.pexels.com/api/" target="_blank" rel="noopener" style="color:var(--acc)">pexels.com/api</a> → ücretsiz hesap → <i>Your API Key</i> → kopyala.</div>
      <div class="row"><input id="pxKey" type="password" placeholder="Pexels API anahtarı" autocomplete="off"></div>
      <div class="row"><button id="pxSave" class="primary">Kaydet</button></div>
      <div class="meta" style="margin-top:12px"><b>+ Pixabay videoları (isteğe bağlı, daha fazla çeşit)</b> <span id="pbStatus" class="pill">…</span><br><a href="https://pixabay.com/api/docs/" target="_blank" rel="noopener" style="color:var(--acc)">pixabay.com/api/docs</a> → ücretsiz hesap → sayfadaki <i>key</i> değerini kopyala.</div>
      <div class="row"><input id="pbKey" type="password" placeholder="Pixabay API anahtarı" autocomplete="off"></div>
      <div class="row"><button id="pbSave">Kaydet</button></div>
    </div>
    <div class="card">
      <b>🎞 Arka plan videoları (isteğe bağlı)</b>
      <div class="meta">Top halkaları kırarken halkaların içinde bu videolar oynar (her 3-5 sn'de bir değişir). Kısa klipler yükle (en fazla 25 MB; çiçek, deniz, şehir, gökyüzü…). Hiç yoksa bot kendi akışkan dokusunu kullanır.</div>
      <div class="row"><input type="file" id="brollFile" accept="video/*" multiple></div>
      <progress id="brollProg" class="hide" max="100" value="0"></progress>
      <div id="brollList" class="list"></div>
    </div>
    <div class="card">
      <b>Şarkı başlangıç noktaları (cues.json)</b>
      <div class="meta">Örnek: {"sarki.mp3": "1:05"} — otomatik videolarda o şarkı bu saniyeden başlar.</div>
      <textarea id="cues" spellcheck="false"></textarea>
      <div class="row"><button id="saveCues" class="primary">Kaydet</button></div>
    </div>
  </section>

  <section id="queue" class="hide">${SEARCH_CARD}
    <div class="card">
      <b>▶ Sıradaki üretim</b> <span id="nextTime" class="pill">…</span>
      <div id="nextInfo" class="meta"></div>
    </div>${PREVIEW_CARD}
    <div class="card">
      <b>⭐ Öncelik sırası</b>
      <div class="meta">Yukarıdan aşağı sırayla üretilip paylaşılır, her video çıkınca listeden düşer. Liste bitince bot rastgele devam eder. <b>Rastgele</b> bıraktığın ayarı bot kendisi seçer. Başlangıç boşsa şarkının viral kısmından başlar.</div>
      <div id="qList"></div>
      <div class="row"><button id="qAdd">+ Şarkı ekle</button><button class="primary" id="qSave">💾 Kaydet</button></div>
      <details style="margin-top:12px"><summary class="meta">Gelişmiş: metin olarak düzenle</summary>
        <div class="meta"><code>şarkı | başlangıç | tema | halka | balls=two-balls | shape=hexagon | mode=heavy | seconds=50 | speed=1.18</code></div>
        <textarea id="queueText" spellcheck="false"></textarea>
        <div class="row"><button id="saveQueue">Metni kaydet</button></div>
      </details>
    </div>
  </section>

${EXTRA_SECTIONS}

  <section id="run" class="hide">
    <div class="card">
      <b>📤 Otomatik paylaşım</b>
      <div class="meta">Günlük otomatik videolar (test videoları değil) üretildikten sonra Instagram Reels ve YouTube Shorts'a kendiliğinden yüklenir.</div>
      <div class="list">
        <div><span>📸 <b>Instagram</b><br><small class="meta" id="igStat">…</small></span>
          <label style="margin:0"><input type="checkbox" id="igOn" style="width:auto"> açık</label></div>
        <div><span>▶️ <b>YouTube Shorts</b><br><small class="meta" id="ytStat">…</small></span>
          <label style="margin:0"><input type="checkbox" id="ytOn" style="width:auto"> açık</label></div>
        <div><span>🎵 <b>TikTok</b><br><small class="meta" id="ttStat">…</small></span>
          <label style="margin:0"><input type="checkbox" id="ttOn" style="width:auto"> açık</label></div>
      </div>
      <details style="margin-top:10px"><summary class="meta">Instagram kurulumu</summary>
        <div class="meta">1) developers.facebook.com → uygulama → Instagram API → "API setup with Unified login" → Create new configuration<br>2) Redirect URL olarak şunu kaydet:<br><code id="igRedir"></code><br>3) Meta App ID, Configuration ID ve App Secret'ı (Ayarlar → Temel) buraya yapıştır → <b>Instagram ile bağlan</b></div>
        <input id="igId" placeholder="Meta App ID"><input id="igCfg" placeholder="Configuration ID (config_id)" style="margin-top:6px"><input id="igSec" type="password" placeholder="Meta App Secret" style="margin-top:6px">
        <div class="row"><button id="igSave">Kaydet</button><button class="primary" id="igConnect">Instagram ile bağlan</button></div>
      </details>
      <details style="margin-top:10px"><summary class="meta">YouTube kurulumu</summary>
        <div class="meta">1) console.cloud.google.com → proje → "YouTube Data API v3"ü etkinleştir<br>2) OAuth izin ekranı (External) → kendi Gmail'ini test kullanıcısı ekle<br>3) Kimlik bilgisi → OAuth istemci (Web) → Yetkili yönlendirme URI:<br><code id="ytRedir"></code><br>4) Client ID ve Secret'ı buraya yapıştır → Kaydet → <b>YouTube ile bağlan</b></div>
        <input id="ytId" placeholder="...apps.googleusercontent.com"><input id="ytSec" type="password" placeholder="Client Secret" style="margin-top:6px">
        <div class="row"><button id="ytSave">Kaydet</button><button class="primary" id="ytConnect">YouTube ile bağlan</button></div>
      </details>
      <details style="margin-top:10px"><summary class="meta">TikTok kurulumu</summary>
        <div class="meta">1) developers.tiktok.com → Manage apps → uygulama oluştur → "Login Kit" + "Content Posting API" (Direct Post açık) ekle<br>2) Redirect URI:<br><code id="ttRedir"></code><br>3) Client Key ve Client Secret'ı buraya yapıştır → <b>TikTok ile bağlan</b><br>Not: TikTok uygulamayı onaylayana kadar videolar sadece gizli olarak yüklenir.</div>
        <input id="ttId" placeholder="Client Key"><input id="ttSec" type="password" placeholder="Client Secret" style="margin-top:6px">
        <div class="row"><button id="ttSave">Kaydet</button><button class="primary" id="ttConnect">TikTok ile bağlan</button></div>
      </details>
    </div>
    <div class="card">
      <b>⏰ Otomatik üretim saatleri</b>
      <div class="meta">Her gün bu saatlerde (Türkiye saati) otomatik video üretilir ve kullanılan şarkı listeden silinir. Birden fazla saat yazabilirsin: <code>11:50, 16:50, 19:50</code></div>
      <label>Saatler</label><input id="schTimes" placeholder="11:50, 16:50, 19:50">
      <label>Her seferde kaç video</label><input id="schCount" type="number" min="1" max="5" value="2">
      <div class="row"><button id="schSave" class="primary">Kaydet</button></div>
    </div>
    <div class="card">
      <label style="margin:0;display:flex;gap:10px;align-items:center"><input type="checkbox" id="footOn" style="width:auto"> <b>🎞️ Görüntü ekle</b></label>
      <div class="meta">İşaretliyse halkalar kırılırken arka planda şarkıya uygun video görüntüleri (Pexels/Pixabay) görünür. İşaretli değilse sade arka plan. Tüm videolara (günlük + elle) uygulanır.</div>
    </div>
    <div class="card">
      <b>Şimdi video üret</b>
      <div class="meta">Otomatik üretim yukarıdaki saatlerde yapılır. Buradan ekstra test videosu üretebilirsin (~15 dk/video, paylaşılmaz).</div>
      <label>Adet</label><input id="rCount" type="number" min="1" max="5" value="1">
      <label>Şarkı (boş = kuyruk / rastgele)</label><input id="rSong" placeholder="ör. stressed out">
      <label>Başlangıç (boş = otomatik nakarat)</label><input id="rStart" placeholder="ör. 1:05">
      <label>Süre sn (boş = 26-30)</label><input id="rSec" type="number" min="10" max="90">
      <div class="row"><button id="runBtn" class="primary">▶️ Üretimi başlat</button></div>
    </div>
    <div class="card"><b>Son çalışmalar</b><div id="runs" class="list"></div></div>
  </section>
</main>
<div class="modal hide" id="ttModal"><div class="card">
  <div class="who"><img id="ttAvatar" alt=""><div><b>Post to TikTok</b><br><small class="meta" id="ttWho"></small></div></div>
  <video id="ttPreview" controls playsinline style="max-height:40vh;margin-top:10px"></video>
  <label>Caption</label><textarea id="ttCaption" style="min-height:90px;font-family:inherit"></textarea>
  <label>Who can view this video</label>
  <select id="ttPrivacy"><option value="" selected disabled>Select privacy</option></select>
  <label>Allow users to</label>
  <label class="chk" id="ttCommentRow"><input type="checkbox" id="ttComment"> Comment</label>
  <label class="chk" id="ttDuetRow"><input type="checkbox" id="ttDuet"> Duet</label>
  <label class="chk" id="ttStitchRow"><input type="checkbox" id="ttStitch"> Stitch</label>
  <label class="chk"><input type="checkbox" id="ttDisclose"> Disclose video content</label>
  <div id="ttDiscloseBox" class="hide" style="padding-left:24px">
    <div class="meta">Turn on to disclose that this video promotes goods or services in exchange for something of value.</div>
    <label class="chk"><input type="checkbox" id="ttYourBrand"> Your brand <small class="meta">(labeled "Promotional content")</small></label>
    <label class="chk"><input type="checkbox" id="ttBranded"> Branded content <small class="meta">(labeled "Paid partnership")</small></label>
  </div>
  <div class="legal" id="ttLegal"></div>
  <div class="row"><button id="ttCancel">Cancel</button><button class="primary" id="ttPost" disabled>Post</button></div>
  <div class="meta" id="ttMsg"></div>
</div></div>
<div class="toast" id="toast"></div>
<script>
const $ = (s) => document.querySelector(s);
const toast = (m) => { const t = $("#toast"); t.textContent = m; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", 3200); };
const fmtSize = (b) => b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : (b / 1e3).toFixed(0) + " KB";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const assetUrl = (id, dl) => "/api/asset?id=" + encodeURIComponent(id) + (dl ? "&dl=1" : "");

async function api(path, opts = {}) {
  const res = await fetch("/api/" + path, { credentials: "same-origin", ...opts });
  if (res.status === 401) { showLogin(); throw new Error("Giriş gerekli"); }
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error(data.error || res.status);
  return data;
}

let firstTime = false;
async function showLogin() {
  try { firstTime = !(await (await fetch("/api/setup/status")).json()).passwordSet; } catch {}
  $("#firstTime").classList.toggle("hide", !firstTime);
  $("#pwLabel").textContent = firstTime ? "Yeni şifre" : "Panel şifresi";
  $("#loginBtn").textContent = firstTime ? "Şifreyi belirle" : "Giriş";
  $("#pw").autocomplete = firstTime ? "new-password" : "current-password";
  $("#login").classList.remove("hide"); $("#tabs").classList.add("hide"); document.querySelectorAll("main>section:not(#login)").forEach((s) => s.classList.add("hide")); }
$("#loginBtn").onclick = async () => {
  const res = await fetch(firstTime ? "/api/setup/password" : "/api/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ password: $("#pw").value }) });
  if (!res.ok) return toast((await res.json().catch(() => ({}))).error || "Şifre yanlış");
  $("#login").classList.add("hide"); $("#pw").value = ""; start();
};
$("#pw").addEventListener("keydown", (e) => e.key === "Enter" && $("#loginBtn").click());

function openTab(name) {
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  ["videos", "music", "queue", "run", "requests", "perf"].forEach((t) => $("#" + t).classList.toggle("hide", t !== name));
  ({ videos: loadVideos, music: loadMusic, queue: loadQueue, run: loadRuns, requests: loadRequests, perf: loadPerf })[name]().catch((e) => toast(e.message));
}
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => openTab(b.dataset.tab));

async function loadVideos() {
  const { videos, error, needsGithub } = await api("videos");
  const box = $("#videos");
  $("#ghSetup").classList.toggle("hide", !needsGithub);
  if (needsGithub) { box.innerHTML = '<div class="empty">GitHub bağlantısı kurulunca videolar burada görünecek.</div>'; return; }
  if (error) { box.innerHTML = '<div class="empty">' + esc(error) + "</div>"; return; }
  if (!videos.length) {
    const { times = [], count = 1 } = await api("schedule").catch(() => ({}));
    box.innerHTML = '<div class="empty">Henüz video yok.' + (times.length ? " Her gün " + esc(times.join(", ")) + " saatlerinde toplam " + times.length * count + " video gelir." : "") + "</div>"; return;
  }
  box.innerHTML = videos.map((v, i) => \`
    <div class="card">
      <video controls playsinline preload="none" \${v.jpg ? 'poster="' + assetUrl(v.jpg.id) + '"' : ""} src="\${assetUrl(v.mp4.id)}"></video>
      <div class="meta">\${esc(v.name)} · 1080×1920 · 60fps · \${fmtSize(v.mp4.size)}</div>
      <div class="meta">💡 Kalite düşmesin: Instagram'a <b>buradan doğrudan</b> paylaş. WhatsApp'tan göndereceksen <b>📎 → Belge</b> olarak gönder (video olarak gönderirsen WhatsApp sıkıştırır).</div>
      \${v.caption ? '<div class="cap">' + esc(v.caption) + "</div>" : ""}
      <div class="row">
        <a class="btn primary" href="\${assetUrl(v.mp4.id, true)}" download="\${esc(v.mp4.name)}">⬇️ İndir (orijinal, \${fmtSize(v.mp4.size)})</a>
        <button data-share="\${i}">📲 Galeriye kaydet / Paylaş</button>
      </div>
      <div class="row"><button data-tt="\${i}">🎵 TikTok'ta paylaş</button></div>
      <div class="row">
        \${v.caption ? '<button data-copy="' + i + '">📋 Açıklamayı kopyala</button>' : ""}
        <button class="danger" data-del="\${esc(v.id)}">🗑 Sil</button>
      </div>
    </div>\`).join("");
  box.querySelectorAll("[data-copy]").forEach((b) => b.onclick = async () => { await navigator.clipboard.writeText(videos[b.dataset.copy].caption); toast("Açıklama kopyalandı"); });
  box.querySelectorAll("[data-share]").forEach((b) => b.onclick = () => shareVideo(videos[b.dataset.share], b));
  box.querySelectorAll("[data-tt]").forEach((b) => b.onclick = () => openTikTok(videos[b.dataset.tt]));
  box.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
    if (!confirm("Bu video kalıcı olarak silinsin mi?")) return;
    await api("video?id=" + encodeURIComponent(b.dataset.del), { method: "DELETE" }); toast("Silindi"); loadVideos();
  });
}

// iOS/Android share sheet → "Videoyu Kaydet" puts it straight into the gallery.
// iOS/Android share sheet → "Videoyu Kaydet" puts the ORIGINAL file into the gallery.
async function shareVideo(v, btn) {
  const name = v.mp4.name;
  const label = btn.textContent;
  try {
    btn.disabled = true;
    const res = await fetch(assetUrl(v.mp4.id), { credentials: "same-origin" });
    if (!res.ok) throw new Error("indirme hatası " + res.status);
    const total = Number(res.headers.get("content-length")) || v.mp4.size;
    const reader = res.body.getReader(); const chunks = []; let got = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value); got += value.length;
      btn.textContent = "⏳ " + Math.round((got / total) * 100) + "% (" + fmtSize(got) + ")";
    }
    const file = new File(chunks, name, { type: "video/mp4" });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      btn.textContent = "📲 Paylaş menüsü…";
      await navigator.share({ files: [file] });
      toast("iPhone: 'Videoyu Kaydet' · Android: 'Galeri' / Instagram seç");
    } else {
      const a = document.createElement("a"); a.href = URL.createObjectURL(file); a.download = name; a.click();
      toast("İndirildi: İndirilenler klasörüne bak");
    }
  } catch (e) { if (e.name !== "AbortError") toast("Kaydedilemedi: " + e.message); }
  finally { btn.disabled = false; btn.textContent = label; }
}

$("#ghSave").onclick = async () => {
  try {
    await api("github-token", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ token: $("#ghToken").value.trim() }) });
    $("#ghToken").value = ""; toast("GitHub bağlandı ✅"); loadVideos();
  } catch (e) { toast(e.message); }
};

async function loadMusic() {
  loadSettings().catch(() => {});
  const { music } = await api("music");
  $("#songCount").textContent = music.length + " şarkı";
  const { times = ["08:00"], count = 2 } = await api("schedule").catch(() => ({}));
  const perDay = times.length * count, days = Math.floor(music.length / Math.max(1, perDay));
  $("#songWarn").classList.toggle("hide", days > 7);
  $("#songWarn").textContent = "⚠️ Şarkılar yaklaşık " + days + " gün yetecek (günde " + perDay + " video). Yeni şarkı ekle!";
  SONGS = music.map((m) => m.name);
  const queued = (await readQueue()).map((it) => it.song.toLowerCase());
  DAMAGED = new Set(music.filter(isDamaged).map((m) => m.name.toLowerCase()));
  $("#musicList").innerHTML = music.length ? music.map((m) => {
    const name = m.name, pos = queued.indexOf(name.toLowerCase());
    const star = pos >= 0 ? '<button disabled>⭐ Sırada #' + (pos + 1) + '</button>'
      : '<button data-prio="' + esc(name) + '">⭐ Öncelik ver</button>';
    return \`<div><span>🎵 \${esc(name)}<br><small class="meta">\${isDamaged(m) ? "⚠️ Dosya bozuk: aynı şarkıyı tekrar yükle (sırası korunur)" : fmtSize(m.size)}</small></span>\${star}<button class="danger" data-name="\${esc(name)}">Sil</button></div>\`;
  }).join("") : '<div class="empty">Henüz şarkı yok — yukarıdan yükle.</div>';
  $("#musicList").querySelectorAll("[data-prio]").forEach((b) => b.onclick = async () => {
    try { const n = await prioritize([b.dataset.prio]); toast("⭐ Öncelik sırasına eklendi (#" + n + ")"); loadMusic(); }
    catch (e) { toast(e.message); }
  });
  $("#musicList").querySelectorAll("[data-name]").forEach((b) => b.onclick = async () => {
    if (!confirm(b.dataset.name + " silinsin mi?")) return;
    await api("music?name=" + encodeURIComponent(b.dataset.name), { method: "DELETE" }); loadMusic();
  });
  $("#cues").value = (await api("cues")) || "{\\n}";
  const { broll } = await api("broll");
  $("#brollList").innerHTML = broll.length ? broll.map((m) => \`<div><span>🎞 \${esc(m.name)}<br><small class="meta">\${fmtSize(m.size)}</small></span><button class="danger" data-bname="\${esc(m.name)}">Sil</button></div>\`).join("") : '<div class="empty">Video yok — bot kendi dokusunu kullanır.</div>';
  $("#brollList").querySelectorAll("[data-bname]").forEach((b) => b.onclick = async () => {
    if (!confirm(b.dataset.bname + " silinsin mi?")) return;
    await api("broll?name=" + encodeURIComponent(b.dataset.bname), { method: "DELETE" }); loadMusic();
  });
}
$("#musicFolder").onchange = (e) => $("#musicFile").onchange(e);
$("#musicFile").onchange = async (e) => {
  const files = [...e.target.files].filter((f) => /\.(mp3|m4a|wav|flac|ogg|opus|aac)$/i.test(f.name));
  if (!files.length) return toast("Şarkı dosyası bulunamadı");
  const prog = $("#upProg");
  prog.classList.remove("hide");
  const done = [];
  for (const [i, f] of files.entries()) {
    prog.value = (i / files.length) * 100;
    if (f.size > 25 * 1024 * 1024) { toast(f.name + ": 25 MB'tan büyük, atlandı"); continue; }
    toast("Yükleniyor " + (i + 1) + "/" + files.length + ": " + f.name);
    try { await api("music?name=" + encodeURIComponent(f.name), { method: "PUT", body: f }); done.push(f.name); }
    catch (err) { toast(f.name + ": " + err.message); }
  }
  if ($("#upPrio").checked && done.length) {
    const names = done.map(storedName);     // same cleaning as the server's safeName()
    try { await prioritize(names); toast("⭐ " + names.length + " şarkı öncelik sırasına eklendi"); } catch (err) { toast(err.message); }
  }
  prog.classList.add("hide"); e.target.value = ""; loadMusic();
};
async function loadSettings() {
  const s = await api("settings");
  $("#pxStatus").textContent = s.pexels ? "✅ bağlı" : "❌ anahtar yok";
  $("#pbStatus").textContent = s.pixabay ? "✅ bağlı" : "— yok";
}
$("#pxSave").onclick = async () => {
  try {
    await api("pexels-key", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ key: $("#pxKey").value.trim() }) });
    $("#pxKey").value = ""; toast("Pexels bağlandı ✅"); loadSettings();
  } catch (e) { toast(e.message); }
};
$("#pbSave").onclick = async () => {
  try {
    await api("pixabay-key", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ key: $("#pbKey").value.trim() }) });
    $("#pbKey").value = ""; toast("Pixabay bağlandı ✅"); loadSettings();
  } catch (e) { toast(e.message); }
};
$("#brollFile").onchange = async (e) => {
  const files = [...e.target.files]; const prog = $("#brollProg");
  prog.classList.remove("hide");
  for (const [i, f] of files.entries()) {
    prog.value = (i / files.length) * 100;
    if (f.size > 25 * 1024 * 1024) { toast(f.name + ": 25 MB'tan büyük"); continue; }
    try { await api("broll?name=" + encodeURIComponent(f.name), { method: "PUT", body: f }); toast("Yüklendi: " + f.name); }
    catch (err) { toast(f.name + ": " + err.message); }
  }
  prog.classList.add("hide"); e.target.value = ""; loadMusic();
};
$("#saveCues").onclick = async () => { try { await api("cues", { method: "PUT", body: $("#cues").value }); toast("Kaydedildi"); } catch (e) { toast(e.message); } };

// ---- priority queue: one line per video, "song | start | theme | rings | key=value ..." ----
let SONGS = [], QUEUE = [];
const isDamaged = (m) => m.size > 0 && m.size < 50 * 1024;   // cut off while uploading
let DAMAGED = new Set();
const Q_OPTS = {
  theme: [["", "Rastgele"], ["aurora", "Aurora"], ["gold", "Altın"], ["mono", "Siyah-beyaz"], ["sunset", "Gün batımı"], ["neon", "Neon"], ["ice", "Buz"], ["ember", "Kor"]],
  rings: [["", "Rastgele"], ["1000", "1000"], ["1500", "1500"], ["2000", "2000"], ["2500", "2500"], ["3000", "3000"]],
  balls: [["", "Rastgele"], ["single", "Tek top"], ["two-balls", "İki top"], ["growing", "Büyüyen top"]],
  shape: [["", "Rastgele"], ["circle", "Daire"], ["square", "Kare"], ["pentagon", "Beşgen"], ["hexagon", "Altıgen"], ["octagon", "Sekizgen"]],
  mode: [["", "Rastgele"], ["classic", "Klasik"], ["heavy", "Ağır"], ["anti-gravity", "Ters yerçekimi"], ["sideways", "Yan yerçekimi"], ["zero-g", "Yerçekimsiz"]],
  speed: [["", "Rastgele"], ["1.0", "Normal hız"], ["1.18", "Hızlandırılmış"]],
};
const Q_LABEL = { theme: "Tema", rings: "Halka sayısı", balls: "Top", shape: "Halka şekli", mode: "Hareket", speed: "Şarkı hızı" };
const storedName = (n) => n.replace(/[\\/\\\\\\x00-\\x1f<>:"|?*]/g, "_").trim();

function parseQueue(text) {
  return text.split(/\\r?\\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("#")).map((l) => {
    const p = l.split("|").map((x) => x.trim());
    const it = { song: p[0] || "", start: p[1] || "", theme: p[2] || "", rings: p[3] || "", balls: "", shape: "", mode: "", seconds: "", speed: "" };
    p.slice(4).forEach((kv) => { const [k, v] = kv.split("="); if (k && k.trim() in it) it[k.trim()] = (v || "").trim(); });
    return it;
  });
}
function queueText(items) {
  return "# Öncelik sırası (panelden düzenlenir)\\n" + items.filter((it) => it.song).map((it) => {
    const extra = ["balls", "shape", "mode", "seconds", "speed"].filter((k) => it[k]).map((k) => k + "=" + it[k]);
    return [it.song.replace(/\\|/g, "_"), it.start, it.theme, it.rings, ...extra].join(" | ");
  }).join("\\n") + "\\n";
}
async function readQueue() { return parseQueue(await api("queue")); }
async function writeQueue(items) { await api("queue", { method: "PUT", body: queueText(items) }); }
async function prioritize(names) {
  const items = await readQueue();
  for (const n of names) if (!items.some((it) => it.song.toLowerCase() === n.toLowerCase())) items.push({ song: n, start: "", theme: "", rings: "", balls: "", shape: "", mode: "", seconds: "", speed: "" });
  await writeQueue(items);
  return items.length;
}

function nextSlot(times) {
  const now = new Date(Date.now() + 3 * 3600e3), mins = now.getUTCHours() * 60 + now.getUTCMinutes();
  const sorted = [...times].sort(), later = sorted.find((t) => { const [h, m] = t.split(":").map(Number); return h * 60 + m > mins; });
  return later ? "bugün " + later : sorted.length ? "yarın " + sorted[0] : "zamanlama yok";
}
function selectHtml(key, value) {
  const opts = Q_OPTS[key].map(([v, l]) => '<option value="' + v + '"' + (v === value ? " selected" : "") + ">" + l + "</option>").join("");
  return "<label>" + Q_LABEL[key] + '</label><select data-k="' + key + '">' + opts + "</select>";
}
function renderQueue() {
  const known = new Set(SONGS.map((s) => s.toLowerCase()));
  $("#qList").innerHTML = QUEUE.length ? QUEUE.map((it, i) => {
    const songs = SONGS.includes(it.song) || !it.song ? SONGS : [it.song, ...SONGS];
    const songSel = '<select data-k="song">' + (it.song ? "" : '<option value="" selected>— şarkı seç —</option>') +
      songs.map((s) => '<option' + (s === it.song ? " selected" : "") + ">" + esc(s) + "</option>").join("") + "</select>";
    const missing = it.song && !known.has(it.song.toLowerCase()) && !SONGS.some((s) => s.toLowerCase().includes(it.song.toLowerCase()))
      ? '<div class="meta" style="color:#ffb020">⚠️ Bu şarkı listede yok, yüklenene kadar atlanır.</div>' : "";
    return '<div class="card" data-i="' + i + '" style="background:#0f121c"><b>#' + (i + 1) + (i === 0 ? " · ▶ sıradaki" : "") + "</b>" +
      "<label>Şarkı</label>" + songSel + missing +
      '<div class="row"><div><label>Başlangıç (dk:sn)</label><input data-k="start" placeholder="viral kısım" value="' + esc(it.start) + '"></div>' +
      '<div><label>Süre (sn)</label><input data-k="seconds" type="number" min="20" max="90" placeholder="26-30" value="' + esc(it.seconds) + '"></div></div>' +
      '<div class="row"><div>' + selectHtml("theme", it.theme) + "</div><div>" + selectHtml("rings", it.rings) + "</div></div>" +
      '<div class="row"><div>' + selectHtml("balls", it.balls) + "</div><div>" + selectHtml("shape", it.shape) + "</div></div>" +
      '<div class="row"><div>' + selectHtml("mode", it.mode) + "</div><div>" + selectHtml("speed", it.speed) + "</div></div>" +
      '<div class="row"><button data-act="up">↑</button><button data-act="down">↓</button><button class="danger" data-act="del">Kaldır</button></div></div>';
  }).join("") : '<div class="empty">Öncelik sırası boş — bot rastgele şarkıyla devam eder.<br>Müzik sekmesinde ⭐ Öncelik ver\\'e bas.</div>';
  $("#qList").querySelectorAll("[data-i]").forEach((card) => {
    const i = Number(card.dataset.i);
    card.querySelectorAll("[data-k]").forEach((el) => el.onchange = () => { QUEUE[i][el.dataset.k] = el.value.trim(); renderNext(); });
    card.querySelectorAll("[data-act]").forEach((b) => b.onclick = () => {
      const j = b.dataset.act === "up" ? i - 1 : i + 1;
      if (b.dataset.act === "del") QUEUE.splice(i, 1);
      else if (j >= 0 && j < QUEUE.length) [QUEUE[i], QUEUE[j]] = [QUEUE[j], QUEUE[i]];
      renderQueue(); renderNext();
    });
  });
}
function renderNext() {
  const it = QUEUE.find((q) => q.song);
  const name = (k) => (Q_OPTS[k].find(([v]) => v === (it && it[k])) || ["", "Rastgele"])[1];
  $("#nextInfo").innerHTML = it
    ? "🎵 <b>" + esc(it.song) + "</b><br>Başlangıç: " + (esc(it.start) || "viral kısım") + " · Süre: " + (it.seconds && +it.seconds !== 40 ? esc(it.seconds) : "26-30") + " sn<br>" +
      ["theme", "rings", "balls", "shape", "mode", "speed"].map((k) => Q_LABEL[k] + ": " + name(k)).join(" · ")
    : "🎲 Öncelik sırası boş: bot rastgele bir şarkı seçecek.";
  renderSearch();
}
async function loadQueue() {
  const [{ music }, text, sch] = await Promise.all([api("music"), api("queue"), api("schedule").catch(() => ({ times: [] }))]);
  SONGS = music.map((m) => m.name);
  DAMAGED = new Set(music.filter(isDamaged).map((m) => m.name.toLowerCase()));
  QUEUE = parseQueue(text);
  $("#queueText").value = text;
  $("#nextTime").textContent = "⏰ " + nextSlot(sch.times || []);
  renderQueue(); renderNext();
  loadPublished().catch((e) => { $("#sOut").innerHTML = '<div class="meta warn">⚠️ Yayınlananlar okunamadı: ' + esc(e.message) + "</div>"; });
  loadPreview().catch((e) => { $("#pvState").textContent = "❌ " + e.message; });
}
$("#qAdd").onclick = () => { QUEUE.push({ song: "", start: "", theme: "", rings: "", balls: "", shape: "", mode: "", seconds: "", speed: "" }); renderQueue(); };
$("#qSave").onclick = async () => {
  if (QUEUE.some((it) => it.start && !/^\\d+(:\\d{1,2}){0,2}(\\.\\d+)?$/.test(it.start))) return toast("Başlangıç örn. 1:05 gibi olmalı");
  try { await writeQueue(QUEUE); toast("✅ Öncelik sırası kaydedildi"); loadQueue(); } catch (e) { toast(e.message); }
};
$("#saveQueue").onclick = async () => { await api("queue", { method: "PUT", body: $("#queueText").value }); toast("Kuyruk kaydedildi"); loadQueue(); };

async function loadSocial() {
  const s = await api("social");
  $("#igRedir").textContent = location.origin + "/api/oauth/instagram/callback";
  $("#ytRedir").textContent = location.origin + "/api/oauth/youtube/callback";
  $("#ttRedir").textContent = location.origin + "/api/oauth/tiktok/callback";
  $("#ttStat").textContent = s.tiktok.connected ? "✅ bağlı" + (s.tiktok.username ? " @" + s.tiktok.username : "") : s.tiktok.appSet ? "🔗 'TikTok ile bağlan'a bas" : "❌ kurulmadı";
  $("#ttOn").checked = s.autopost.tiktok !== false;
  $("#igStat").textContent = s.instagram.connected ? "✅ bağlı" + (s.instagram.username ? " @" + s.instagram.username : "") : s.instagram.appSet ? "🔗 'Instagram ile bağlan'a bas" : "❌ kurulmadı";
  $("#ytStat").textContent = s.youtube.connected ? "✅ bağlı" : s.youtube.appSet ? "🔗 'YouTube ile bağlan'a bas" : "❌ kurulmadı";
  $("#igOn").checked = s.autopost.instagram; $("#ytOn").checked = s.autopost.youtube;
}
const saveAuto = () => api("social/autopost", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ instagram: $("#igOn").checked, youtube: $("#ytOn").checked, tiktok: $("#ttOn").checked }) }).then(() => toast("Kaydedildi"));
$("#igOn").onchange = saveAuto; $("#ytOn").onchange = saveAuto; $("#ttOn").onchange = saveAuto;
// Instagram also sends the Unified-login configuration id
const appBody = (platform, id, sec) => JSON.stringify({
  platform, appId: $(id).value.trim(), appSecret: $(sec).value.trim(),
  ...(platform === "instagram" ? { configId: $("#igCfg").value.trim() } : {}),
});
const saveApp = (platform, id, sec) => async () => {
  try {
    await api("social/app", { method: "POST", headers: { "content-type": "application/json" }, body: appBody(platform, id, sec) });
    $(sec).value = ""; toast("Kaydedildi — şimdi 'bağlan'a bas"); loadSocial();
  } catch (e) { toast(e.message); }
};
$("#igSave").onclick = saveApp("instagram", "#igId", "#igSec");
// "Connect" saves the typed ID/secret first (if any), then goes to the consent screen
const connect = (platform, id, sec) => async () => {
  try {
    if ($(id).value.trim() || $(sec).value.trim() || (platform === "instagram" && $("#igCfg").value.trim())) {
      await api("social/app", { method: "POST", headers: { "content-type": "application/json" }, body: appBody(platform, id, sec) });
    }
    const s = await api("social");
    if (!s[platform].appSet) return toast(platform === "instagram" ? "App ID, Configuration ID ve Secret'ı doldur" : "Önce ID ve Secret kutularını doldur");
    location.href = "/api/oauth/" + platform + "/start";
  } catch (e) { toast(e.message); }
};
$("#igConnect").onclick = connect("instagram", "#igId", "#igSec");
$("#ytConnect").onclick = connect("youtube", "#ytId", "#ytSec");
$("#ytSave").onclick = saveApp("youtube", "#ytId", "#ytSec");
$("#ttSave").onclick = saveApp("tiktok", "#ttId", "#ttSec");
$("#ttConnect").onclick = connect("tiktok", "#ttId", "#ttSec");

async function loadSchedule() {
  const s = await api("schedule");
  $("#schTimes").value = s.times.join(", "); $("#schCount").value = s.count;
}
$("#schSave").onclick = async () => {
  try {
    await api("schedule", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ times: $("#schTimes").value, count: $("#schCount").value }) });
    toast("Saatler kaydedildi ✅"); loadSchedule();
  } catch (e) { toast(e.message); }
};

async function loadRuns() {
  loadSchedule().catch(() => {});
  loadFootage().catch(() => {});
  loadSocial().catch(() => {});
  const { runs, disabled, error } = await api("runs");
  const icon = (r) => r.status !== "completed" ? "⏳" : r.conclusion === "success" ? "✅" : "❌";
  $("#runs").innerHTML = disabled ? '<div class="empty">Önce Videolar sekmesinden GitHub bağlantısını kur.</div>'
    : error ? '<div class="empty">' + esc(error) + "</div>"
    : runs.map((r) => \`<div><span>\${icon(r)} \${new Date(r.created).toLocaleString("tr-TR")}<br><small class="meta">\${esc(r.event === "workflow_dispatch" ? "tetiklendi" : r.event)} · \${esc(r.conclusion || r.status)}</small></span><a class="btn" href="\${esc(r.url)}" target="_blank" rel="noopener">Detay</a></div>\`).join("") || '<div class="empty">Henüz çalışma yok.</div>';
}
async function loadFootage() { $("#footOn").checked = (await api("footage")).on; }
$("#footOn").onchange = async () => {
  try {
    await api("footage", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ on: $("#footOn").checked }) });
    toast($("#footOn").checked ? "Görüntü eklenecek" : "Görüntü eklenmeyecek");
  } catch (e) { toast(e.message); }
};
$("#runBtn").onclick = async () => {
  const body = { count: $("#rCount").value, song: $("#rSong").value.trim(), start: $("#rStart").value.trim(), seconds: $("#rSec").value };
  try { await api("run", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }); toast("Başlatıldı! ~15 dk/video sonra Videolar'da."); setTimeout(loadRuns, 4000); }
  catch (e) { toast(e.message); }
};

// ---- Post to TikTok (follows TikTok's Content Posting API UX rules: creator shown,
// no default privacy, interactions off by default, disclosure, consent text)
const TT_LABELS = { PUBLIC_TO_EVERYONE: "Everyone", MUTUAL_FOLLOW_FRIENDS: "Friends", FOLLOWER_OF_CREATOR: "Followers", SELF_ONLY: "Only me" };
let ttVideo = null;
function ttUpdate() {
  const branded = $("#ttBranded").checked, disclose = $("#ttDisclose").checked;
  $("#ttDiscloseBox").classList.toggle("hide", !disclose);
  const self = [...$("#ttPrivacy").options].find((o) => o.value === "SELF_ONLY");
  if (self) { self.disabled = disclose && branded; if (self.disabled && self.selected) $("#ttPrivacy").value = ""; }
  const needType = disclose && !branded && !$("#ttYourBrand").checked;
  $("#ttPost").disabled = !$("#ttPrivacy").value || needType;
  const music = '<a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank">Music Usage Confirmation</a>';
  const bc = '<a href="https://www.tiktok.com/legal/page/global/bc-policy/en" target="_blank">Branded Content Policy</a>';
  $("#ttLegal").innerHTML = "By posting, you agree to TikTok's " + (disclose && branded ? bc + " and " : "") + music + ".";
  $("#ttMsg").textContent = needType ? "You need to indicate if your content promotes yourself, a third party, or both." : "";
}
async function openTikTok(v) {
  ttVideo = v;
  $("#ttMsg").textContent = "";
  $("#ttModal").classList.remove("hide");
  $("#ttPreview").src = assetUrl(v.mp4.id);
  $("#ttCaption").value = (v.caption || "").trim();
  ["ttComment", "ttDuet", "ttStitch", "ttDisclose", "ttYourBrand", "ttBranded"].forEach((id) => { $("#" + id).checked = false; });
  try {
    const c = await api("social/tt-creator");
    $("#ttAvatar").src = c.avatar || "";
    $("#ttWho").textContent = "Posting to " + (c.nickname || "") + (c.username ? " (@" + c.username + ")" : "");
    $("#ttPrivacy").innerHTML = '<option value="" selected disabled>Select privacy</option>' +
      c.privacy.map((p) => '<option value="' + esc(p) + '">' + esc(TT_LABELS[p] || p) + "</option>").join("");
    [["Comment", c.commentOff], ["Duet", c.duetOff], ["Stitch", c.stitchOff]].forEach(([n, off]) => {
      $("#tt" + n).disabled = off; $("#tt" + n + "Row").classList.toggle("off", off);
    });
  } catch (e) { $("#ttMsg").textContent = "TikTok: " + e.message; }
  ttUpdate();
}
["ttPrivacy", "ttDisclose", "ttYourBrand", "ttBranded"].forEach((id) => { $("#" + id).onchange = ttUpdate; });
$("#ttCancel").onclick = () => { $("#ttModal").classList.add("hide"); $("#ttPreview").pause(); };
$("#ttPost").onclick = async () => {
  const btn = $("#ttPost");
  btn.disabled = true; $("#ttMsg").textContent = "Uploading to TikTok…";
  try {
    const r = await api("social/tt-post", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({
      assetId: ttVideo.mp4.id, title: $("#ttCaption").value, privacy: $("#ttPrivacy").value,
      allowComment: $("#ttComment").checked, allowDuet: $("#ttDuet").checked, allowStitch: $("#ttStitch").checked,
      yourBrand: $("#ttDisclose").checked && $("#ttYourBrand").checked, brandedContent: $("#ttDisclose").checked && $("#ttBranded").checked,
    }) });
    $("#ttMsg").textContent = "Uploaded. TikTok is processing your video — it can take a few minutes to appear on your profile.";
    for (let i = 0; i < 30; i++) {
      await new Promise((res) => setTimeout(res, 5000));
      const st = await api("social/tt-status?id=" + encodeURIComponent(r.publishId));
      if (st.status === "PUBLISH_COMPLETE") { $("#ttMsg").textContent = "✅ Posted to TikTok."; break; }
      if (st.status === "FAILED") { $("#ttMsg").textContent = "❌ TikTok: " + (st.reason || "failed"); break; }
      $("#ttMsg").textContent = "Processing on TikTok… (" + st.status + ")";
    }
  } catch (e) { $("#ttMsg").textContent = "❌ " + e.message; btn.disabled = false; }
};

${EXTRA_JS}
${SEARCH_JS}
async function start() {
  $("#tabs").classList.remove("hide");
  openTab("videos");
  api("requests").then((d) => { REQ = d; showReqCount(); }).catch(() => {});
}
if (/FBAN|FBAV|Instagram|WhatsApp|; wv[)]/i.test(navigator.userAgent)) $("#inapp").classList.remove("hide");
api("videos").then(start).catch(() => {});
</script>
</body></html>`;
