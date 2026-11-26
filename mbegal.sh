#!/usr/bin/env bash
# Launcher Mbegal — pakai venv lokal kalau ada, kalau tidak pakai python sistem
cd "$(dirname "$0")"
if [ -x ".venv/bin/python" ]; then
  exec .venv/bin/python mbegal.py "$@"
else
  exec python3 mbegal.py "$@"
fi
