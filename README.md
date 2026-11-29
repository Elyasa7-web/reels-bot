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
Worker (`https://reels-bot.elyasakapucu75.workers.dev`), KV, `WORKER_URL` değişkeni ve cron-job.org görevi hazır. Kalan:
1. **GitHub token:** https://github.com/settings/personal-access-tokens/new → *Repository access: Only select → reels-bot* →
   *Permissions: Actions = Read and write, Contents = Read and write* → *Generate* → kopyala.
2. **Kurulum betiği:** `powershell -ExecutionPolicy Bypass -File setup_secrets.ps1`
   → panel şifreni ve token'ı sorar, Worker'a kaydeder; sonra panoya kopyaladığı değerleri:
   - GitHub → Settings → Secrets → Actions → **New secret** `BOT_TOKEN`
   - cron-job.org → görev → **Edit → Advanced → Headers**: `Authorization` = panodaki değer
3. Panelden bir şarkı yükle ve **▶️ Üret** ile ilk videoyu dene.

Elle tetikleme: Panel → **▶️ Üret** veya GitHub → Actions → *Daily reels* → *Run workflow*.
