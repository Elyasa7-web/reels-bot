# Reels Bot — Ring Escape videoları (GitHub Actions + Cloudflare)

Her sabah **08:00'de (Türkiye)** otomatik **2 video** üretir. Videoları telefondan izler, indirir, paylaşırsın.

```
cron-job.org (08:00) ──► Cloudflare Worker /api/cron/run ──► GitHub Actions (render, ~15 dk/video)
                                   │                                   │
       telefon paneli ─────────────┤                       müzikleri KV'den çeker,
       (videolar, müzik, kuyruk)   │                       videoları GitHub Releases'a yükler
                                   ├── Workers KV: müzik, kuyruk, başlangıç noktaları, geçmiş
                                   └── GitHub Releases (özel repo): videolar

Tamamen ücretsiz, kart gerektirmez.
```

| Klasör | Ne |
|---|---|
| `reels_bot/` | Video üretici (Python). Ayrıntı: [reels_bot/README.md](reels_bot/README.md) |
| `worker/` | Cloudflare Worker: telefon paneli + API |
| `.github/workflows/daily-reels.yml` | Render işi |
| `setup_secrets.ps1` | Şifre/anahtar kurulumu (bir kez) |

## Müzik nasıl eklenir? 🎵
**Telefondan / bilgisayardan (önerilen):** Panel → **🎵 Müzik** → *Şarkı yükle* → mp3/m4a seç.
Dosya Cloudflare KV'ye kaydedilir (şarkı başına en fazla 25 MB). Bot her sabah buradan **rastgele** seçer
(son 10 videoda kullanılanları tekrarlamaz). Dosya adı videoda şarkı adı olarak yazılır,
örn. `twenty one pilots - Stressed Out.mp3`.

- **Belirli şarkı + belirli saniye:** Panel → **📋 Kuyruk** → `stressed out | 0:45 | gold` (her satır 1 video, kullanılınca silinir)
- **Bir şarkının hep aynı yerden başlaması:** Panel → Müzik → *başlangıç noktaları*: `{"sarki.mp3": "1:05"}`
- Başlangıç verilmezse bot şarkının en güçlü kısmını (nakarat/drop) kendisi bulur.
- Müzikler git'e **girmez** (telif) — sadece Cloudflare KV'de durur.

## Videoları telefona indirme 📲
Panel adresini (`https://reels-bot.<hesap>.workers.dev`) telefonda aç → şifreyle gir →
**⬇️ İndir** (dosyalara) veya **📲 Kaydet / Paylaş** (doğrudan Galeri/Fotoğraflar veya Instagram'a).
**📋 Açıklamayı kopyala** ile hazır açıklama + hashtag'leri al. İpucu: tarayıcıda "Ana ekrana ekle" → uygulama gibi açılır.

## Kurulum (bir kez)
Worker, KV, `WORKER_URL`, cron-job.org görevi hazır. Elle girilecek gizli anahtar **yok**:
GitHub Actions Worker'a GitHub OIDC ile bağlanır; cron sadece 08:00–08:20 arası ve günde 1 kez kabul edilir.
1. Paneli aç → **ilk girişte şifreni belirle**.
2. GitHub token sayfasında **Generate** → token'ı kopyala → panelde **GitHub bağlantısı** kutusuna yapıştır → Kaydet.
3. **▶️ Üret** ile ilk videoyu dene.

Elle tetikleme: Panel → **▶️ Üret** veya GitHub → Actions → *Daily reels* → *Run workflow*.

## KARAR HATTI (ikinci bot) 📖
Seyircinin yorumlarda verdiği kararla ilerleyen Türkçe hikâye serisi. Müzik botundan ayrı çalışır: kendi paneli
(`karar-hatti-bot.<hesap>.workers.dev`, şifre aynı), kendi hafızası, kendi Instagram hesabı (@karar.hatti) ve kendi YouTube kanalı (@kararhatti) vardır. **Zamanlayıcısı yoktur:**
1. Panelde oyları ve yorumları gör, **"… ile devam et"** butonuyla kararı seç → bot devamını yazar.
2. Bot metni verir; ElevenLabs'te seslendir, MP3'ü panele yükle, **Videoyu hazırla**'ya bas (abonelik anahtarı varsa bot sesi kendisi yapar). Video, kapak ve açıklama yaklaşık 30 dakikada hazır olur.
3. Videoyu izle, **Paylaş**'a bas → bağlı olan yerlerde (Instagram ve YouTube Shorts) yayınlanır. Basmadan hiçbir şey paylaşılmaz. İki yerin oyları toplanır.

| Klasör | Ne |
|---|---|
| `story_bot/` | Hikâye, ses, resim ve video (Python). Sezon planı: `story_bot/seasons/` |
| `story_worker/` | Panel + oylar + yapay zekâ bağlantıları (Cloudflare) |
| `.github/workflows/story.yml` | Bölüm hazırlama ve paylaşma işi |
