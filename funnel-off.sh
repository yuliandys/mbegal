#!/usr/bin/env bash
# Matikan Tailscale Funnel
command -v tailscale >/dev/null || { echo "tailscale tidak ditemukan di PATH"; exit 1; }
tailscale funnel reset
echo "Funnel dimatikan."
