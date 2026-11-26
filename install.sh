#!/usr/bin/env bash
# Install Mbegal - Video Downloader (Linux / macOS / Termux)
set -e
cd "$(dirname "$0")"

echo "== Install Mbegal =="
# Python
if ! command -v python3 >/dev/null; then
  echo "Python3 belum ada."
  if command -v pkg >/dev/null; then echo "Termux: pkg install python ffmpeg"; pkg install -y python ffmpeg;
  elif command -v apt >/dev/null; then sudo apt update && sudo apt install -y python3 python3-venv ffmpeg;
  else echo "Install python3 + ffmpeg manual dulu ya."; exit 1; fi
fi
# ffmpeg (untuk gabung video+audio & convert MP3)
command -v ffmpeg >/dev/null || echo "⚠ ffmpeg belum ada — kualitas gabungan & MP3 mungkin gagal. Install: apt/pkg install ffmpeg"

echo "Membuat virtual environment..."
python3 -m venv .venv 2>/dev/null || python3 -m venv .venv --without-pip
.venv/bin/python -m pip install -q --upgrade pip yt-dlp || .venv/bin/pip install -q yt-dlp
chmod +x mbegal.py mbegal.sh
echo ""
echo "✅ Selesai! Cara pakai:"
echo "   ./mbegal.sh <link-video>"
echo "   ./mbegal.sh <link-video> -q 720"
echo "   ./mbegal.sh <link-video> --audio"
