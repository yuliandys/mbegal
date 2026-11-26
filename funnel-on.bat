@echo off
REM Nyalakan Tailscale Funnel - WAJIB password.txt terisi (Funnel = publik)
cd /d %~dp0
if not defined PORT set PORT=8090
set TS=tailscale
where tailscale >nul 2>&1 || set TS=%ProgramFiles%\Tailscale\tailscale.exe
if not exist password.txt (echo password.txt belum ada - isi dulu satu baris password. & pause & exit /b 1)
"%TS%" funnel --bg %PORT% || "%TS%" funnel %PORT%
"%TS%" funnel status
pause
