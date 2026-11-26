#!/usr/bin/env bash
# Jalankan Mbegal Web UI — buka http://localhost:8090
cd "$(dirname "$0")"
export PORT="${PORT:-8090}"
# Mode lokal: buka browser otomatis (set VDL_OPEN_BROWSER=0 untuk mematikan)
export VDL_OPEN_BROWSER="${VDL_OPEN_BROWSER:-1}"
if [ -x ".venv/bin/python" ]; then
  exec .venv/bin/python web.py
else
  exec python3 web.py
fi
