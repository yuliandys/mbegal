#!/usr/bin/env bash
# Bangun Mbegal versi SATU FILE: dist/mbegal.pyz (zipapp)
# Isi: web.py + sniffer.py + public/ + yt-dlp (vendored).
# Playwright TIDAK ikut (terlalu besar) — Sniffer aktif hanya bila
# playwright terpasang di Python yang menjalankan file ini.
# Pakai:  ./dist/mbegal.pyz        (Linux, atau: python3 dist/mbegal.pyz)
#         python dist\mbegal.pyz   (Windows)
# Data (downloads/, notes.json, password.txt) dibuat di folder kerja saat ini.
set -e
cd "$(dirname "$0")"
PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"
STAGE="$(mktemp -d)"
mkdir -p dist
cp web.py "$STAGE/__main__.py"
cp sniffer.py "$STAGE/"
cp terabox.py "$STAGE/"
cp -r public "$STAGE/"
echo "Memasukkan yt-dlp ke arsip..."
"$PY" -m pip install -q --target "$STAGE" yt-dlp
find "$STAGE" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
"$PY" -m zipapp "$STAGE" -p "/usr/bin/env python3" -o dist/mbegal.pyz
chmod +x dist/mbegal.pyz
rm -rf "$STAGE"
echo "✅ Selesai: dist/mbegal.pyz ($(du -h dist/mbegal.pyz | cut -f1))"
echo "Jalankan dari folder mana pun:  python3 dist/mbegal.pyz   lalu buka http://localhost:8090"
