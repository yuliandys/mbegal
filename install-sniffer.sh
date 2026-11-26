#!/usr/bin/env bash
# Pasang Sniffer (Playwright + Chromium) — fitur opsional Mbegal
# Setelah ini, Mbegal bisa menangkap stream dari halaman web yang tidak dikenal yt-dlp.
set -e
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then echo "Jalankan install.sh dulu."; exit 1; fi
.venv/bin/pip install playwright
.venv/bin/python -m playwright install chromium
echo ""
echo "✅ Sniffer terpasang. Restart start-web.sh — badge 'Sniffer aktif' akan muncul."
echo "Catatan Termux/Android: Chromium Playwright umumnya tidak jalan di Termux;"
echo "fitur ini untuk PC/Linux/Windows. Di Termux Mbegal tetap jalan tanpa Sniffer."
