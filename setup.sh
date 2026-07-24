#!/usr/bin/env bash
# YTDownloader Pro v5.0 - Linux/Mac setup
set -e

echo "== YTDownloader Pro v5.0 setup =="

if ! command -v python3 &> /dev/null; then
  echo "Python 3 tidak ditemukan. Silakan install Python 3.9+ terlebih dahulu."
  exit 1
fi

python3 -m venv venv
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

mkdir -p downloads temp

echo ""
if command -v ffmpeg &> /dev/null; then
  echo "ffmpeg terdeteksi: OK (merge resolusi tinggi, subtitle, konversi audio akan berfungsi)"
else
  echo "PERINGATAN: ffmpeg tidak ditemukan di PATH."
  echo "  Tanpa ffmpeg, hanya resolusi progresif native (biasanya 360p) yang tersedia,"
  echo "  dan subtitle/konversi audio tidak akan berfungsi."
  echo "  Install: sudo apt install ffmpeg   (atau: brew install ffmpeg di macOS)"
fi

echo ""
echo "Setup selesai. Jalankan aplikasi dengan:"
echo "  ./run.sh          (development)"
echo "  ./run-prod.sh     (production, via Gunicorn)"
