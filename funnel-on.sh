#!/usr/bin/env bash
# Nyalakan Tailscale Funnel untuk Mbegal (akses dari internet via *.ts.net)
# WAJIB: password.txt sudah diisi! Funnel = publik.
PORT="${PORT:-8090}"
command -v tailscale >/dev/null || { echo "tailscale tidak ditemukan di PATH"; exit 1; }
cd "$(dirname "$0")"
if [ ! -s password.txt ]; then
  echo "❌ password.txt kosong — Funnel itu PUBLIK. Isi password dulu, baru nyalakan funnel."
  exit 1
fi
tailscale funnel --bg "$PORT" || tailscale funnel "$PORT"
tailscale funnel status
