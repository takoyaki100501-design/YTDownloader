# YTDownloader Pro v5.0

Aplikasi web downloader video/audio cross-platform berbasis **Flask + yt-dlp**, dengan UI dark/light mode modern, mendukung download dari YouTube dan platform lain yang didukung yt-dlp.

## Fitur

- Analisis URL via yt-dlp → judul, channel, durasi, thumbnail, semua format
- 3 mode download: **Video + Audio** (group by ekstensi, termasuk resolusi hasil gabungan otomatis video-only + audio-only via ffmpeg), **Video Saja**, **Audio Saja** (semua bitrate & codec)
- **Playlist**: deteksi otomatis, pilih item mana saja, satu preset kualitas untuk semua, progress per-item
- Subtitle (.srt) & konversi audio (MP3/M4A/Opus/WAV) opsional, saat ffmpeg tersedia
- Tombol **Batalkan** untuk download tunggal maupun playlist yang sedang berjalan
- Mendukung situs apa pun yang didukung yt-dlp (YouTube, TikTok, Instagram, Facebook, X/Twitter, Vimeo, Twitch, SoundCloud, dll) — tidak ada logika khusus YouTube
- Progress real-time untuk analisis & download (persen, speed, ETA)
- Auto numbering (`001_nama.mp4`), auto folder per channel/playlist, custom filename
- Riwayat download & pengaturan tersimpan (`download_history.json`, `config.json`)
- File serving via `/api/download-file/<path>` — bisa diunduh dari HP/PC manapun di jaringan, auto-trigger save-to-device di mobile
- Cross-platform: Windows, Linux, macOS, VPS, Docker, cPanel hosting

## Struktur Proyek

```
ytdownloader-pro/
├── app.py                  # Flask backend
├── wsgi.py                 # entrypoint Gunicorn
├── passenger_wsgi.py       # entrypoint cPanel
├── requirements.txt
├── config.json
├── download_history.json
├── templates/index.html
├── static/css/style.css
├── static/js/app.js
├── static/img/             # taruh favicon.ico & icon-512.png di sini
├── downloads/               # hasil download
├── temp/                    # file sementara saat proses download
├── deploy/
│   ├── ytdownloader-pro.service   # systemd unit (VPS)
│   └── nginx.conf                 # reverse proxy + SSL
├── Dockerfile
├── docker-compose.yml
├── setup.sh / run.sh / run-prod.sh   (Linux/Mac)
├── setup.bat / run.bat               (Windows)
└── make_shortcut.py        # buat shortcut desktop Windows dengan icon custom
```

## Instalasi & Menjalankan

### Windows (lokal)
```
setup.bat
run.bat
```
Untuk membuat shortcut desktop dengan icon custom:
```
venv\Scripts\activate
pip install pywin32 winshell
python make_shortcut.py
```

### Linux / Mac (lokal)
```bash
chmod +x setup.sh run.sh run-prod.sh
./setup.sh
./run.sh
```

### Linux / Mac (production, via Gunicorn)
```bash
./run-prod.sh
```

### Docker
```bash
docker-compose up -d
```
Akses di `http://localhost:5000`.

### VPS Ubuntu (systemd + Nginx + SSL)
```bash
sudo mkdir -p /opt/ytdownloader-pro
sudo cp -r . /opt/ytdownloader-pro
cd /opt/ytdownloader-pro
python3 -m venv venv && venv/bin/pip install -r requirements.txt

sudo cp deploy/ytdownloader-pro.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ytdownloader-pro

sudo cp deploy/nginx.conf /etc/nginx/sites-available/ytdownloader-pro
sudo ln -s /etc/nginx/sites-available/ytdownloader-pro /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d download.example.com
```

### cPanel (shared hosting)
1. Buka **Setup Python App**, buat app baru dengan entrypoint `passenger_wsgi.py`.
2. Upload seluruh isi folder proyek ke direktori app.
3. Jalankan `pip install -r requirements.txt` via terminal cPanel (atau tombol "Run Pip Install").
4. Restart app dari panel cPanel.

### Cloudflare
- **Tunnel (Argo):** `cloudflared tunnel --url http://localhost:5000`, lalu arahkan domain ke tunnel tersebut.
- **Atau:** deploy ke VPS seperti di atas, lalu arahkan DNS domain (proxied, orange cloud) ke IP VPS — Cloudflare otomatis menyediakan HTTPS di depan.

## Konfigurasi

| Env Var | Default | Keterangan |
|---|---|---|
| `PORT` | `5000` | Port server |
| `HOST` | `0.0.0.0` | Bind address |
| `FLASK_DEBUG` | `0` | `1` untuk mode debug (development only) |

`config.json` menyimpan preferensi UI (tema, auto-folder, auto-numbering, dll), diedit otomatis lewat menu **Pengaturan** di aplikasi atau langsung lewat API `/api/config`.

## Icon / PWA

Taruh file berikut di `static/img/`:
- `favicon.ico` — multi-size 16×16 s/d 256×256
- `icon-512.png`, `icon-192.png` — untuk PWA/mobile home screen

File ikon tidak disertakan dalam paket ini — silakan generate dari logo Anda (mis. via [realfavicongenerator.net](https://realfavicongenerator.net)) dan letakkan di path di atas.

## Catatan Penting

- Aplikasi memanggil `yt-dlp` sebagai modul Python jika tersedia (`import yt_dlp`), atau fallback ke executable `yt-dlp` di PATH.
- **`ffmpeg` wajib terinstall di sistem** agar: (1) resolusi tinggi bisa digabung dari stream video-only + audio-only, (2) subtitle bisa dikonversi ke `.srt`, (3) audio bisa dikonversi ke MP3/M4A/Opus/WAV. Tanpa ffmpeg, hanya format progresif native (biasanya 360p) dan format asli yang tersedia. Cek status di `/api/health` (`ffmpeg_available`).
  - Ubuntu/Debian: `sudo apt install ffmpeg`
  - macOS: `brew install ffmpeg`
  - Windows: unduh dari [ffmpeg.org](https://ffmpeg.org/download.html) dan tambahkan ke PATH
- Batas ukuran upload/permintaan diset 16GB (`MAX_CONTENT_LENGTH`), sesuaikan `client_max_body_size` di Nginx jika deploy di belakang reverse proxy.
- Hormati Ketentuan Layanan platform sumber (mis. YouTube ToS) dan hukum hak cipta yang berlaku di wilayah Anda saat menggunakan aplikasi ini.
