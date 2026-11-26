@echo off
REM Mode server: Mbegal bisa diakses perangkat lain (LAN / Tailscale).
cd /d %~dp0
if not exist password.txt echo PERINGATAN: password.txt belum ada - server terbuka tanpa login!
set HOST=0.0.0.0
if not defined PORT set PORT=8090
call start-web.bat
