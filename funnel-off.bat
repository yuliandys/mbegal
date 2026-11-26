@echo off
cd /d %~dp0
set TS=tailscale
where tailscale >nul 2>&1 || set TS=%ProgramFiles%\Tailscale\tailscale.exe
"%TS%" funnel reset
echo Funnel dimatikan.
pause
