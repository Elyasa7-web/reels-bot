# Ring Escape Reels Bot

Instagram/YouTube Shorts için 1080x1920, 60fps "ring escape" top simülasyonu videoları üretir.

## Nasıl çalışır
- Top ortadaki çemberin içinde zıplar, sayaç sabit kalır, müzik boğuk ve kısık çalar.
- Müziğin güçlü anlarında (drop/vuruş) top boşluktan kaçar. Hizalı boşluklardan geçerken halkaları **tek tek** kırar
  (saniyede 60–130), sayaç tek tek düşer, müzik açılır ve yükselir. Tünel bitince top geri sekip içeri döner.
- Sonda uzun bir final kaçışı olur ve sayaç müzikle birlikte tam 0'a iner.
- Halka sayısı video süresinden hesaplanır, sayaç müzik bitince tam 0'a iner. Ardından ses görselleştiricili outro gelir.
- Tema, halka sıklığı, spiral yönü, dönüş hızı, bloom gücü ve sped-up her videoda **rastgele** seçilir.

## Müzik ekleme
Şarkı dosyalarını (`.mp3 .m4a .wav .flac .ogg`) `music/` klasörüne at. Bot her videoda rastgele birini seçer
ve son 10 videoda kullanılanları tekrar etmez.

## İstediğin şarkının istediğin yeri
**Tek seferlik:**
```
python make_reel.py --song "şarkı adı" --start 1:05
```
`--theme gold`, `--speed 1.18` (sped up), `--speed 1.0` (normal), `--rings 3000`, `--seconds 50` de eklenebilir.

**Sıraya koyma (otomatik çalışmada kullanılır):** `queue.txt` içine her satıra bir video yaz:
```
şarkı adı | 1:05 | gold | 3000
başka şarkı | 0:42
```
Bot önce sıradakileri yapar, kullanılan satırı siler. Sıra boşsa rastgele seçer.

**Bir şarkının kalıcı başlangıç noktası:** `music/cues.json`
```json
{ "sarki.mp3": "1:05" }
```
Başlangıç verilmezse bot şarkının en güçlü kısmını (nakarat/drop) kendisi bulur.

## Çıktılar (`output/`)
- `TARİH_tema.mp4`: video
- `TARİH_tema.txt`: hazır açıklama + hashtag
- `TARİH_tema.jpg`: kapak görseli
- `history.json`: üretim geçmişi

## Ayarlar (`config.json`)
| Ayar | Anlamı |
|---|---|
| `fps` | 60 (akıcı) veya 30 (iki kat hızlı render) |
| `duration_min/max` | video süresi aralığı (sn) |
| `break_rate_min/max` | kaçış sırasında saniyede kırılan halka (halka sayısı = kaçış süreleri × bu) |
| `muffle_cutoff_hz` | içerideyken boğukluk (düşük = daha boğuk) |
| `muffle_gain_db` | içerideyken ses kısma (dB) |
| `reactive_audio` | `false` = efekt kapalı, düz müzik |
| `speedup_probability` | sped-up versiyon olasılığı |
| `bloom_strength` | parlama gücü |

## Otomatik günde 2 video
`run_daily.bat` her çağrıldığında 1 video üretir. Windows Görev Zamanlayıcı ile günde 2 kez çalışır
(örneğin 10:00 ve 19:00). Bilgisayar o saatte açık olmalıdır. Log: `bot.log`.
