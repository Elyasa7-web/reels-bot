// Panel parts for the request inbox, the performance tab and the preview card.
// Inserted into PANEL_HTML (panel.js); uses its $, api, esc, toast, SONGS, QUEUE helpers.
// String.raw: backslashes reach the browser as written; no backticks or ${ in here.

export const EXTRA_CSS = String.raw`
nav{display:grid;grid-template-columns:repeat(3,1fr)}@media(min-width:620px){nav{grid-template-columns:repeat(6,1fr)}}
.bars{margin-top:8px}.bar{display:grid;grid-template-columns:minmax(80px,32%) 1fr auto;gap:10px;align-items:center;padding:5px 0;font-size:14px}
.bar i{display:block;height:10px;border-radius:0 4px 4px 0;background:var(--acc);min-width:2px}.bar.few{opacity:.55}
.bar b{font-variant-numeric:tabular-nums;font-weight:600}.bar span{word-break:break-word}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}.tiles div{background:#0f121c;border-radius:12px;padding:10px}
.tiles b{display:block;font-size:20px}.tiles small{color:var(--mute)}
.quote{background:#0f121c;border-radius:10px;padding:10px;margin-top:8px;white-space:pre-wrap;word-break:break-word}
.warn{color:#ffb020}`;

export const EXTRA_TABS = String.raw`
    <button data-tab="requests">📥 İstekler <span id="reqCount"></span></button>
    <button data-tab="perf">📊 Performans</button>`;

export const PREVIEW_CARD = String.raw`
    <div class="card">
      <b>👀 Önizleme</b> <span id="pvState" class="pill">…</span>
      <div class="meta">Sıradaki videonun ilk 10 saniyesi, küçük boy (birkaç dakika sürer). Paylaşılmaz, kuyruk değişmez.</div>
      <div id="pvBox"></div>
      <div class="row"><button id="pvMake" class="primary">👀 Önizleme hazırla</button></div>
    </div>`;

export const EXTRA_SECTIONS = String.raw`
  <section id="requests" class="hide">
    <div class="card">
      <b>📥 Şarkı istekleri</b>
      <div class="meta">Videolarının altındaki cevaplanmamış yorumlar. Şarkıyı seçip onayla: öncelik sırasına girer, video çıkınca yazdığın cevap yoruma <b>otomatik ve herkese açık</b> gönderilir. <code>{part}</code> yerine Part numarası yazılır.</div>
      <div id="reqErr" class="meta warn"></div>
      <div class="row"><button id="reqReload">🔄 Yenile</button></div>
    </div>
    <div id="reqOpen"></div>
    <div id="reqList"></div>
  </section>

  <section id="perf" class="hide"></section>`;

export const EXTRA_JS = String.raw`
// ---- request inbox ----
const REPLY_DEFAULT = "Your song is out now 🔥 {part} is live on our page. Thanks for the request!";
const sendJson = (path, body) => api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const PLATFORM = { youtube: "▶️ YouTube", instagram: "📸 Instagram" };
const reqHead = (c) => "<b>" + esc(c.user || "bilinmeyen") + '</b> <span class="pill">' + PLATFORM[c.platform] + '</span><div class="quote">' + esc(c.text) + "</div>";
let REQ = { comments: [], open: [] };

async function loadRequests() {
  $("#reqList").innerHTML = '<div class="empty">Yorumlar okunuyor…</div>';
  const [data, { music }] = await Promise.all([api("requests"), api("music")]);
  SONGS = music.map((m) => m.name);
  REQ = data;
  renderRequests();
}
function showReqCount() {
  const n = REQ.comments.filter((c) => c.likely).length;
  $("#reqCount").textContent = n ? "(" + n + ")" : "";
}
function renderRequests() {
  showReqCount();
  const errs = Object.entries(REQ.errors || {}).filter(([, e]) => e).map(([p, e]) => PLATFORM[p] + " yorumları okunamadı: " + e);
  $("#reqErr").textContent = errs.length ? "⚠️ " + errs.join(" · ") : "";
  $("#reqOpen").innerHTML = REQ.open.map((c, i) => '<div class="card" data-o="' + i + '">' + reqHead(c) +
    '<div class="meta">🎵 ' + esc(c.song) + "<br>💬 " + esc(c.reply) + "</div>" +
    (c.status === "failed" ? '<div class="meta warn">⚠️ Cevap gönderilemedi: ' + esc(c.error) + "</div>" : '<div class="meta">⏳ Video çıkınca cevaplanacak</div>') +
    '<div class="row">' + (c.status === "failed" ? '<button class="primary" data-a="retry">Cevabı tekrar gönder</button>' : "") +
    '<button class="danger" data-a="cancel">Vazgeç</button></div></div>').join("");
  const options = SONGS.map((s) => "<option>" + esc(s) + "</option>").join("");
  const card = (c, i) => '<div class="card" data-c="' + i + '">' + reqHead(c) +
    '<label>Şarkı</label><select data-f="song"><option value="">— şarkı seç —</option>' + options + "</select>" +
    '<div class="meta">Listede yoksa önce Müzik sekmesinden yükle, sonra Yenile\'ye bas.</div>' +
    '<label>Video çıkınca yazılacak cevap</label><input data-f="reply" maxlength="500" value="' + esc(REPLY_DEFAULT) + '">' +
    '<div class="row"><button class="primary" data-a="approve">✅ Onayla</button><button data-a="skip">Geç</button></div></div>';
  const split = [[true, "🎵 İstek gibi görünenler"], [false, "Diğer yorumlar"]].map(([likely, title]) => {
    const cards = REQ.comments.map((c, i) => c.likely === likely ? card(c, i) : "").join("");
    return cards ? (likely ? "<b>" + title + "</b>" + cards : "<details><summary class=\"meta\">" + title + "</summary>" + cards + "</details>") : "";
  }).join("");
  $("#reqList").innerHTML = split || '<div class="empty">Cevaplanmamış yorum yok.</div>';
  $("#reqList").querySelectorAll("[data-c]").forEach((el) => {
    const c = REQ.comments[Number(el.dataset.c)], song = el.querySelector("[data-f=song]");
    if (c.song) song.value = c.song;                       // the server's best guess
    el.querySelectorAll("[data-a]").forEach((b) => b.onclick = () => decide(c, b, song.value, el.querySelector("[data-f=reply]").value.trim()));
  });
  $("#reqOpen").querySelectorAll("[data-o]").forEach((el) => el.querySelectorAll("[data-a]").forEach((b) => b.onclick = async () => {
    const c = REQ.open[Number(el.dataset.o)];
    b.disabled = true;
    try { await sendJson("requests", { action: b.dataset.a, platform: c.platform, id: c.id }); toast(b.dataset.a === "retry" ? "Cevap gönderildi ✅" : "Vazgeçildi (şarkı kuyrukta kalır)");
      REQ = { ...REQ, open: REQ.open.filter((x) => x !== c) }; renderRequests();
    } catch (e) { b.disabled = false; toast(e.message); }
  }));
}
async function decide(c, btn, song, reply) {
  const approve = btn.dataset.a === "approve";
  if (approve && !song) return toast("Önce şarkıyı seç");
  if (approve && !reply) return toast("Cevap boş olamaz");
  btn.disabled = true;
  try {
    await sendJson("requests", { action: btn.dataset.a, platform: c.platform, id: c.id, user: c.user, text: c.text, song, reply });
    if (approve) toast("⭐ Öncelik sırasında #" + await queuePlace(song));
    REQ = { ...REQ, comments: REQ.comments.filter((x) => x !== c), open: approve ? [...REQ.open, { ...c, song, reply, status: "waiting" }] : REQ.open };
    renderRequests();
  } catch (e) { btn.disabled = false; toast(e.message); }
}
async function queuePlace(song) {
  await prioritize([song]);
  return (await readQueue()).findIndex((it) => it.song.toLowerCase() === song.toLowerCase()) + 1 || "son";
}
$("#reqReload").onclick = () => loadRequests().catch((e) => toast(e.message));

// ---- performance ----
const num = (n) => n === null || n === undefined ? "—" : Number(n).toLocaleString("tr-TR");
const PERF_TITLES = { hour: "⏰ Saat", theme: "🎨 Tema", shape: "⬡ Halka şekli", mode: "🪐 Hareket", balls: "⚪ Top", trail: "☄️ Top izi", hook: "💬 Açılış yazısı" };
const TRAIL = { comet: "Kuyruklu yıldız", rainbow: "Gökkuşağı", fire: "Ateş", glow: "Parıltı" };
const FEW = 2;
const perfName = (g, v) => g === "trail" ? TRAIL[v] || v : ((Q_OPTS[g] || []).find(([k]) => k === v) || [v, v])[1];
function bars(g, rows) {
  if (!rows.length) return "";
  const max = Math.max(1, ...rows.map((r) => r.avg));
  return '<div class="card"><b>' + PERF_TITLES[g] + '</b><div class="bars">' + rows.map((r) => {
    const tip = perfName(g, r.name) + ": ortalama " + num(r.avg) + " izlenme, " + r.count + " video";
    return '<div class="bar' + (r.count < FEW ? " few" : "") + '" title="' + esc(tip) + '"><span>' + esc(perfName(g, r.name)) + '<br><small class="meta">' + r.count + " video</small></span>" +
      '<div><i style="width:' + (100 * r.avg / max).toFixed(1) + '%"></i></div><b>' + num(r.avg) + "</b></div>";
  }).join("") + "</div></div>";
}
async function loadPerf() {
  const box = $("#perf");
  box.innerHTML = '<div class="empty">Sayılar okunuyor…</div>';
  const d = await api("performance").catch((e) => { box.innerHTML = '<div class="empty">Okunamadı: ' + esc(e.message) + "</div>"; throw e; });
  const igKnown = d.videos.some((v) => v.instagram !== null);
  const warned = d.videos.filter((v) => v.warning);
  const row = (v) => "<div><span>" + (v.part ? "Part " + v.part + " · " : "") + esc(v.song) +
    '<br><small class="meta">' + (v.time ? new Date(v.time).toLocaleDateString("tr-TR") + " " + esc(v.hour) : "") + " · YouTube " + num(v.youtube) + " · Instagram " + num(v.instagram) +
    (v.young ? " · 🆕 yeni" : "") + "</small>" + (v.warning ? '<br><small class="warn">⚠️ ' + esc(v.warning) + "</small>" : "") + "</span><b>" + num(v.views) + "</b>" +
    (v.url ? '<a class="btn" href="' + esc(v.url) + '" target="_blank" rel="noopener">Aç</a>' : "") + "</div>";
  const best = [...d.videos].sort((a, b) => b.views - a.views);
  box.innerHTML = '<div class="card"><b>📊 Toplam</b><div class="tiles"><div><b>' + num(d.totals.views) + "</b><small>izlenme</small></div><div><b>" + num(d.totals.youtube) +
    "</b><small>YouTube</small></div><div><b>" + num(igKnown ? d.totals.instagram : null) + "</b><small>Instagram</small></div></div>" +
    '<div class="meta">' + d.totals.videos + " paylaşılan video. Aşağıdaki ortalamalara en az 20 saatlik " + d.totals.judged + " video girer; tek videoluk satırlar soluk, henüz güvenilmez. YouTube anlık, Instagram son üretimdeki sayıdır.</div>" +
    (igKnown ? "" : '<div class="meta warn">⚠️ Instagram izlenmeleri okunamıyor: bağlantıda "istatistik" izni (instagram_manage_insights) yok. Ortalamalar şimdilik sadece YouTube.</div>') +
    (d.youtubeError ? '<div class="meta warn">⚠️ YouTube okunamadı: ' + esc(d.youtubeError) + "</div>" : "") + "</div>" +
    '<div class="card"><b>⚠️ YouTube engelleri</b><div class="list">' + (warned.map(row).join("") || '<div><span class="meta">' + (d.youtubeError ? "Kontrol edilemedi." : "Engellenen video yok.") + "</span></div>") +
    '</div><div class="meta">Sadece gelire el koyan telif talepleri burada görünmez; onlar YouTube Studio\'dadır.</div></div>' +
    Object.keys(PERF_TITLES).map((g) => bars(g, d.groups[g] || [])).join("") +
    '<div class="card"><b>🎵 Şarkılar (en çok izlenen üstte)</b><div class="list">' + (best.map(row).join("") || '<div class="empty">Henüz paylaşılan video yok.</div>') + "</div></div>";
}

// ---- preview ----
let PREVIEW = null, pvTimer = null;
const pvBusy = (run) => Boolean(run && run.status !== "completed");
async function loadPreview() {
  clearTimeout(pvTimer);
  const { meta, run } = await api("preview");
  const failed = run && run.status === "completed" && run.conclusion === "failure";
  $("#pvState").textContent = pvBusy(run) ? "⏳ hazırlanıyor" : failed ? "❌ son deneme başarısız" : meta ? "✅ hazır" : "henüz yok";
  $("#pvMake").disabled = pvBusy(run);
  if (meta && (!PREVIEW || PREVIEW.id !== meta.id)) renderPreview(meta);
  if (pvBusy(run)) pvTimer = setTimeout(() => { if (!$("#queue").classList.contains("hide")) loadPreview().catch(() => {}); }, 15000);
}
function renderPreview(meta) {
  PREVIEW = meta;
  const s = meta.settings, name = (k) => esc((Q_OPTS[k].find(([v]) => v === s[k]) || [s[k], s[k]])[1]);
  $("#pvBox").innerHTML = '<video controls playsinline preload="metadata" style="max-height:50vh;margin-top:10px" src="/api/preview-video?id=' + encodeURIComponent(meta.id) + '"></video>' +
    '<div class="meta">🎵 <b>' + esc(s.song) + "</b><br>Başlangıç " + esc(s.start) + " · " + esc(s.seconds) + " sn · " + ["theme", "rings", "balls", "shape", "mode", "speed"].map((k) => Q_LABEL[k] + ": " + name(k)).join(" · ") + "</div>" +
    '<div class="row"><button id="pvUse">✅ Bu ayarlarla üret</button></div>' +
    '<div class="meta">Ayarlar sıraya yazılır. Topun yolu her videoda yeniden hesaplandığı için birebir aynı olmaz.</div>';
  $("#pvUse").onclick = async () => {
    try {
      const items = await readQueue(), at = items.findIndex((it) => it.song.toLowerCase() === s.song.toLowerCase());
      const next = at < 0 ? [{ ...s }, ...items] : items.map((it, i) => i === at ? { ...it, ...s } : it);
      await writeQueue(next); toast("✅ Ayarlar #" + (at < 0 ? 1 : at + 1) + " sıraya yazıldı"); loadQueue();
    } catch (e) { toast(e.message); }
  };
}
$("#pvMake").onclick = async () => {
  const it = QUEUE.find((q) => q.song);
  if (it && !SONGS.some((s) => s.toLowerCase() === it.song.toLowerCase())) return toast("Sıradaki şarkı yüklü değil");
  $("#pvMake").disabled = true;
  try {
    await sendJson("preview", { line: it ? queueText([it]).split("\n")[1] : "" });
    toast("👀 Önizleme hazırlanıyor, birkaç dakika sürer"); $("#pvState").textContent = "⏳ hazırlanıyor";
    pvTimer = setTimeout(() => loadPreview().catch(() => {}), 15000);
  } catch (e) { $("#pvMake").disabled = false; toast(e.message); }
};
`;
