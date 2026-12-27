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
.meta a{color:var(--acc)}.warn{color:#ffb020}`;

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
      <div class="meta">Videolarının altındaki bütün yorumlar ve yorumlara yazılan cevaplar. Şarkıyı seçip <b>Onayla ve cevapla</b>'ya bas: şarkı öncelik sırasına girer, cevap yoruma <b>hemen ve herkese açık</b> yazılır. İstek değilse <b>Kendin yaz</b> ile kendi cevabını gönder, kuyruk değişmez. <code>{part}</code> yerine videonun Part numarası gelir. Cevapladıktan sonra o şarkının sırasını değiştirme, Part numarası tutmaz.</div>
      <div id="reqErr" class="meta warn"></div>
      <div class="row"><button id="reqReload">🔄 Yenile</button></div>
    </div>
    <div id="reqOpen"></div>
    <div id="reqList"></div>
  </section>

  <section id="perf" class="hide"></section>`;

export const EXTRA_JS = String.raw`
// ---- request inbox ----
const REPLY_DEFAULT = "Your song is on the list 🔥 It will be out in {part}. Thanks for the request!";
const sendJson = (path, body) => api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const PLATFORM = { youtube: "▶️ YouTube", instagram: "📸 Instagram" };
const reqDate = (at) => { const d = new Date(at); return isNaN(d) ? "" : d.toLocaleString("tr-TR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); };
const reqLink = (c) => c.platform === "youtube" && /^[\w-]{11}$/.test(c.media || "") ? "https://www.youtube.com/watch?v=" + c.media + "&lc=" + encodeURIComponent(c.id)
  : /^https:\/\/www\.instagram\.com\//.test(c.media || "") ? c.media : "";
const reqHead = (c) => "<b>" + esc(c.user || "bilinmeyen") + '</b> <span class="pill">' + PLATFORM[c.platform] + "</span>" +
  '<div class="meta">' + [reqDate(c.at), c.parent ? "↳ " + (c.parentUser ? esc(c.parentUser) + " yorumuna cevap" : "bizim yorumumuza cevap") : "",
    reqLink(c) ? '<a href="' + esc(reqLink(c)) + '" target="_blank" rel="noopener">videoda aç</a>' : ""].filter(Boolean).join(" · ") + "</div>" +
  '<div class="quote">' + esc(c.text) + "</div>";
let REQ = { comments: [], handled: [], open: [], lastPart: 0 };
const isUploaded = (q) => SONGS.some((s) => s.toLowerCase().includes(q.toLowerCase().replace(/\.\w{2,4}$/, "")));
// Part number of a song = last posted Part + its place in the queue (a song not in it yet goes last;
// songs that are not uploaded are skipped by the bot, so they take no number).
function partOf(song, items) {
  const ready = items.filter((it) => isUploaded(it.song));
  const at = ready.findIndex((it) => it.song.toLowerCase() === song.toLowerCase());
  return REQ.lastPart + (at < 0 ? ready.length : at) + 1;
}

async function loadRequests() {
  $("#reqList").innerHTML = '<div class="empty">Yorumlar okunuyor…</div>';
  const [data, { music }, queue] = await Promise.all([api("requests"), api("music"), readQueue()]);
  SONGS = music.map((m) => m.name);
  REQ = data; QUEUE = queue;
  renderRequests();
}
function showReqCount() {
  const n = REQ.comments.filter((c) => c.likely && !c.talk).length;
  $("#reqCount").textContent = n ? "(" + n + ")" : "";
}
function renderRequests() {
  showReqCount();
  const errs = Object.entries(REQ.errors || {}).filter(([, e]) => e).map(([p, e]) => PLATFORM[p] + " yorumları okunamadı: " + e);
  $("#reqErr").textContent = errs.length ? "⚠️ " + errs.join(" · ") : "";
  $("#reqOpen").innerHTML = REQ.open.map((c, i) => '<div class="card" data-o="' + i + '">' + reqHead(c) +
    '<div class="meta">' + (c.song ? "🎵 " + esc(c.song) + "<br>" : "") + "💬 " + esc(c.reply.replace(/\{part\}/gi, "Part " + c.part)) + "</div>" +
    '<div class="meta warn">⚠️ ' + (c.song ? "Şarkı sırada ama cevap gönderilemedi: " : "Cevap gönderilemedi: ") + esc(c.error) + "</div>" +
    '<div class="row"><button class="primary" data-a="retry">Cevabı tekrar gönder</button>' +
    '<button class="danger" data-a="cancel">Vazgeç</button></div></div>').join("");
  const options = SONGS.map((s) => "<option>" + esc(s) + "</option>").join("");
  const card = (c, i) => '<div class="card" data-c="' + i + '">' + reqHead(c) + (c.held
    ? '<div class="meta warn">⚠️ YouTube bu yorumu bekletiyor, izleyiciler görmüyor. Cevaplamak için önce YouTube Studio → Yorumlar bölümünden onayla.</div><div class="row"><button data-a="skip">Geç</button></div></div>'
    : c.likely && !c.talk ? songForm + fold("✍️ Kendin yaz (şarkı eklemeden)", manualForm(c), c.draft) + skipRow
    : manualForm(c) + fold("🎵 Şarkı isteği olarak onayla", songForm) + skipRow);
  const fold = (title, body, open) => '<details style="margin-top:10px"' + (open ? " open" : "") + '><summary class="meta">' + title + "</summary>" + body + "</details>";
  const skipRow = '<div class="row"><button data-a="skip">Geç</button></div></div>';
  const manualForm = (c) => '<label>Kendi cevabın (şarkı eklenmez, kuyruk değişmez)</label><textarea data-f="manual" maxlength="450" rows="3" style="min-height:0" placeholder="Cevabını yaz…">' + esc(c.draft || "") + "</textarea>" +
    '<div class="row"><button class="primary" data-a="reply">💬 Cevabımı gönder</button></div>';
  const songForm =
    '<label>Şarkı</label><select data-f="song"><option value="">— şarkı seç —</option>' + options + "</select>" +
    '<div class="meta">Listede yoksa önce Müzik sekmesinden yükle, sonra Yenile\'ye bas.</div>' +
    '<label>Yoruma yazılacak cevap</label><input data-f="reply" maxlength="500" value="' + esc(REPLY_DEFAULT) + '"><div class="meta" data-f="final"></div>' +
    '<div class="row"><button class="primary" data-a="approve">✅ Onayla ve cevapla</button></div>';
  const split = [[true, "🎵 İstek gibi görünenler"], [false, "Diğer yorumlar"]].map(([likely, title]) => {
    const cards = REQ.comments.map((c, i) => !c.talk && c.likely === likely ? card(c, i) : "").filter(Boolean);
    return cards.length ? "<b>" + title + " (" + cards.length + ")</b>" + cards.join("") : "";
  }).join("");
  const talk = REQ.comments.map((c, i) => c.talk ? card(c, i) : "").filter(Boolean);
  const old = (REQ.handled || []).map((c) => '<div class="card">' + reqHead(c) + '<div class="meta">' + (c.skipped ? "Geçildi" : "✅ Cevaplandı") + "</div></div>").join("");
  $("#reqList").innerHTML = (split || '<div class="empty">Cevaplanmamış yorum yok.</div>') +
    (talk.length ? '<details><summary class="meta">💬 Cevapladığın kişilerin sonradan yazdıkları (' + talk.length + ")</summary>" + talk.join("") + "</details>" : "") +
    (old ? '<details><summary class="meta">✅ Cevaplanan ve geçilen yorumlar (' + REQ.handled.length + ")</summary>" + old + "</details>" : "");
  $("#reqList").querySelectorAll("[data-c]").forEach((el) => {
    const c = REQ.comments[Number(el.dataset.c)];
    el.querySelectorAll("[data-a]").forEach((b) => b.onclick = () => decide(c, b, el.querySelector("[data-f=song]")?.value, el.querySelector("[data-f=reply]")?.value.trim()));
    if (c.held) return;
    const manual = el.querySelector("[data-f=manual]");
    manual.oninput = () => { c.draft = manual.value; };       // kept when the list is drawn again
    const song = el.querySelector("[data-f=song]");
    const reply = el.querySelector("[data-f=reply]"), final = el.querySelector("[data-f=final]");
    if (c.song) song.value = c.song;                       // the server's best guess
    const show = () => { final.textContent = song.value ? "Yazılacak: " + (c.parent && c.user ? "@" + c.user.replace(/^@/, "") + " " : "") + reply.value.replace(/\{part\}/gi, "Part " + partOf(song.value, QUEUE)) : "Şarkıyı seçince Part numarası burada görünür."; };
    song.onchange = show; reply.oninput = show; show();
  });
  $("#reqOpen").querySelectorAll("[data-o]").forEach((el) => el.querySelectorAll("[data-a]").forEach((b) => b.onclick = async () => {
    const c = REQ.open[Number(el.dataset.o)];
    b.disabled = true;
    try { await sendJson("requests", { action: b.dataset.a, platform: c.platform, id: c.id }); toast(b.dataset.a === "retry" ? "Cevap gönderildi ✅" : c.song ? "Vazgeçildi (şarkı kuyrukta kalır)" : "Vazgeçildi");
      REQ = { ...REQ, open: REQ.open.filter((x) => x !== c) }; renderRequests();
    } catch (e) { b.disabled = false; toast(e.message); }
  }));
}
async function decide(c, btn, song, reply) {
  if (btn.dataset.a === "reply") return sendManual(c, btn);
  const approve = btn.dataset.a === "approve";
  if (approve && !song) return toast("Önce şarkıyı seç");
  if (approve && !reply) return toast("Cevap boş olamaz");
  btn.disabled = true;
  try {
    const who = { action: btn.dataset.a, platform: c.platform, id: c.id, parent: c.parent, user: c.user, text: c.text };
    if (!approve) await sendJson("requests", who);
    else if (!(await approveRequest(who, song, reply))) return;
    REQ = { ...REQ, comments: REQ.comments.filter((x) => x !== c) };
    renderRequests();
  } catch (e) { btn.disabled = false; toast(e.message); }
}
// The owner's own words: only the comment is answered, no song is picked or queued.
async function sendManual(c, btn) {
  const reply = (c.draft || "").trim();
  if (!reply) return toast("Önce cevabını yaz");
  btn.disabled = true;
  try {
    const who = { platform: c.platform, id: c.id, parent: c.parent, user: c.user, text: c.text };
    const res = await sendJson("requests", { ...who, action: "reply", reply });
    if (res.ok) toast("✅ Cevabın gönderildi");
    else { REQ = { ...REQ, open: [...REQ.open, { ...who, reply, error: res.error }] }; toast("Cevap gönderilemedi, yukarıdan tekrar dene"); }
    REQ = { ...REQ, comments: REQ.comments.filter((x) => x !== c), handled: res.ok ? [c, ...(REQ.handled || [])] : REQ.handled };
    renderRequests();
  } catch (e) { btn.disabled = false; toast(e.message); }
}
// Queue first, then the public reply. A video may have been posted since this page was
// opened, so the numbers are read again and a changed Part is shown before anything is sent.
async function approveRequest(who, song, reply) {
  const shown = partOf(song, QUEUE);
  const [fresh, queue] = await Promise.all([api("requests"), readQueue()]);
  REQ = fresh; QUEUE = queue;
  const part = partOf(song, queue);
  if (part !== shown) { renderRequests(); toast("Sıra değişmiş: yeni numara Part " + part + ". Kontrol edip tekrar bas."); return false; }
  await prioritize([song]);
  const res = await sendJson("requests", { ...who, song, reply, part });
  if (res.ok) toast("✅ Cevap yazıldı: Part " + part);
  else { REQ = { ...REQ, open: [...REQ.open, { ...who, song, reply, part, error: res.error }] }; toast("Şarkı sırada ama cevap gönderilemedi"); }
  QUEUE = queue.some((it) => it.song.toLowerCase() === song.toLowerCase()) ? queue : [...queue, { song }];
  REQ = { ...REQ, comments: REQ.comments.filter((x) => x.id !== who.id) };
  return true;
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
async function loadPreview() {
  clearTimeout(pvTimer);
  const { meta, run, pending } = await api("preview");
  const failed = run && run.status === "completed" && run.conclusion === "failure";
  $("#pvState").textContent = pending ? "⏳ hazırlanıyor" : failed ? "❌ son deneme başarısız" : meta ? "✅ hazır" : "henüz yok";
  $("#pvMake").disabled = pending;
  if (meta && (!PREVIEW || PREVIEW.id !== meta.id)) renderPreview(meta);
  if (pending) pvTimer = setTimeout(() => { if (!$("#queue").classList.contains("hide")) loadPreview().catch(() => {}); }, 15000);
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
  const bad = QUEUE.find((q) => DAMAGED.has(q.song.toLowerCase()));
  if (bad) toast("⚠️ " + bad.song + " bozuk, atlandı. Tekrar yükle.");
  const it = QUEUE.find((q) => q.song && !DAMAGED.has(q.song.toLowerCase()));      // same song the bot will take
  if (it && !SONGS.some((s) => s.toLowerCase() === it.song.toLowerCase())) return toast("Sıradaki şarkı yüklü değil");
  $("#pvMake").disabled = true;
  try {
    await sendJson("preview", { line: it ? queueText([it]).split("\n")[1] : "" });
    toast("👀 Önizleme hazırlanıyor, birkaç dakika sürer"); $("#pvState").textContent = "⏳ hazırlanıyor";
    pvTimer = setTimeout(() => loadPreview().catch(() => {}), 15000);
  } catch (e) { $("#pvMake").disabled = false; toast(e.message); }
};
`;
