#!/usr/bin/env bash
# Mode server: Mbegal bisa diakses perangkat lain (LAN / Tailscale).
# SANGAT disarankan isi password.txt dulu!
cd "$(dirname "$0")"
if [ ! -s password.txt ]; then
  echo "⚠ password.txt kosong/tidak ada — server akan terbuka tanpa login!"
  echo "  Isi password.txt satu baris dulu bila ini bisa dijangkau orang lain."
fi
export HOST=0.0.0.0
export PORT="${PORT:-8090}"
exec ./start-web.sh
