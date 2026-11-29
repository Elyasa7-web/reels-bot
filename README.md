# Reels Bot — Ring Escape videoları (GitHub Actions + Cloudflare)

Her sabah **08:00'de (Türkiye)** otomatik **2 video** üretir. Videoları telefondan izler, indirir, paylaşırsın.

```
cron-job.org (08:00) ──► Cloudflare Worker /api/cron/run ──► GitHub Actions (render, ~15 dk/video)
                                   │                                   │
                       telefon paneli (videolar,            müzikleri çeker, videoları yükler
                       müzik, kuyruk, şimdi üret)  ◄──── Cloudflare R2 (music/, videos/, state/)
```

| Klasör | Ne |
|---|---|
| `reels_bot/` | Video üretici (Python). Ayrıntı: [reels_bot/README.md](reels_bot/README.md) |
| `worker/` | Cloudflare Worker: telefon paneli + API |
| `.github/workflows/daily-reels.yml` | Render işi |
| `setup_secrets.ps1` | Şifre/anahtar kurulumu (bir kez) |

## Müzik nasıl eklenir? 🎵
**Telefondan / bilgisayardan (önerilen):** Panel → **🎵 Müzik** → *Şarkı yükle* → mp3/m4a seç.
Dosya Cloudflare R2'de `music/` klasörüne gider. Bot her sabah buradan **rastgele** seçer
(son 10 videoda kullanılanları tekrarlamaz). Dosya adı videoda şarkı adı olarak yazılır,
örn. `twenty one pilots - Stressed Out.mp3`.

- **Belirli şarkı + belirli saniye:** Panel → **📋 Kuyruk** → `stressed out | 0:45 | gold` (her satır 1 video, kullanılınca silinir)
- **Bir şarkının hep aynı yerden başlaması:** Panel → Müzik → *başlangıç noktaları*: `{"sarki.mp3": "1:05"}`
- Başlangıç verilmezse bot şarkının en güçlü kısmını (nakarat/drop) kendisi bulur.
- Müzikler git'e **girmez** (telif) — sadece R2'de durur.

## Videoları telefona indirme 📲
Panel adresini (`https://reels-bot.<hesap>.workers.dev`) telefonda aç → şifreyle gir →
**⬇️ İndir** (dosyalara) veya **📲 Kaydet / Paylaş** (doğrudan Galeri/Fotoğraflar veya Instagram'a).
**📋 Açıklamayı kopyala** ile hazır açıklama + hashtag'leri al. İpucu: tarayıcıda "Ana ekrana ekle" → uygulama gibi açılır.

## Kurulum (bir kez)
1. Cloudflare panelinde **R2'yi etkinleştir**, sonra: `cd worker && npx wrangler r2 bucket create reels-bot && npx wrangler deploy`
2. GitHub → Settings → Developer settings → **Fine-grained token**: sadece `reels-bot` reposu, *Actions: Read and write*.
3. `powershell -ExecutionPolicy Bypass -File setup_secrets.ps1` → panel şifreni ve GitHub token'ını sorar,
   Worker'a kaydeder; `BOT_TOKEN`'ı GitHub secret'a, `CRON_TOKEN`'ı cron-job.org'a yapıştırman için panoya kopyalar.
4. GitHub repo → Settings → Secrets and variables → Actions → **Variables**: `WORKER_URL` = Worker adresi.
5. **cron-job.org**: URL `https://reels-bot.<hesap>.workers.dev/api/cron/run`, her gün **08:00**, saat dilimi
   *Europe/Istanbul*, header `Authorization: Bearer <CRON_TOKEN>`.

Elle tetikleme: Panel → **▶️ Üret** veya GitHub → Actions → *Daily reels* → *Run workflow*.
