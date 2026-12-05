"""Toplu müzik yükleyici.

muzik_ekle/ klasörüne attığın bütün şarkıları (mp3, m4a, wav, flac, ogg…) botun
müzik listesine (Cloudflare KV) yükler. 25 MB'tan büyük ya da mp3 olmayan dosyalar
önce 192 kbps mp3'e çevrilir. Yüklenen dosyalar muzik_ekle/yuklendi/ içine taşınır,
böylece aynı şarkı iki kez yüklenmez.

Çalıştırmak için: toplu_muzik_yukle.bat dosyasına çift tıkla.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INBOX = ROOT / "muzik_ekle"
DONE = INBOX / "yuklendi"
WORKER_DIR = ROOT / "worker"
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac", ".webm", ".mp4"}
KV_MAX = 25 * 1024 * 1024
NPX = "npx.cmd" if sys.platform == "win32" else "npx"


def to_mp3(src: Path, tmp_dir: Path) -> Path:
    out = tmp_dir / (src.stem + ".mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "2",
                    "-ar", "44100", "-b:a", "192k", str(out)], check=True)
    return out


def upload(path: Path, name: str) -> bool:
    meta = json.dumps({"size": path.stat().st_size,
                       "uploaded": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    res = subprocess.run([NPX, "wrangler", "kv", "key", "put", "--binding", "KV", "--remote",
                          f"music:{name}", "--path", str(path), "--metadata", meta],
                         cwd=WORKER_DIR, capture_output=True, text=True)
    if res.returncode != 0:
        print("   HATA:", (res.stderr or res.stdout).strip().splitlines()[-1:])
    return res.returncode == 0


def main() -> None:
    INBOX.mkdir(exist_ok=True)
    DONE.mkdir(exist_ok=True)
    files = sorted(p for p in INBOX.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS)
    if not files:
        print(f"\n'{INBOX}' klasöründe şarkı yok. Şarkı dosyalarını oraya at ve tekrar çalıştır.\n")
        return
    print(f"\n{len(files)} şarkı bulundu, yükleniyor...\n")
    ok = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, src in enumerate(files, 1):
            print(f"[{i}/{len(files)}] {src.name}")
            try:
                path = src
                if src.suffix.lower() != ".mp3" or src.stat().st_size > KV_MAX:
                    path = to_mp3(src, Path(tmp))
                if path.stat().st_size > KV_MAX:
                    print("   ATLANDI: mp3'e çevrildikten sonra bile 25 MB'tan büyük (çok uzun).")
                    continue
                if upload(path, path.stem + ".mp3"):
                    shutil.move(str(src), DONE / src.name)
                    ok += 1
                    print("   ✓ yüklendi")
            except subprocess.CalledProcessError:
                print("   HATA: dosya okunamadı/çevrilemedi")
    print(f"\nBitti: {ok}/{len(files)} şarkı botun listesine eklendi.\n")


if __name__ == "__main__":
    main()
