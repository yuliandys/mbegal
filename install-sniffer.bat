@echo off
REM Pasang Sniffer (Playwright + Chromium) - fitur opsional Mbegal
cd /d %~dp0
if not exist ".venv\Scripts\python.exe" (echo Jalankan install.bat dulu. & pause & exit /b 1)
.venv\Scripts\python.exe -m pip install playwright
.venv\Scripts\python.exe -m playwright install chromium
echo.
echo Selesai. Restart start-web.bat - badge "Sniffer aktif" akan muncul.
pause
