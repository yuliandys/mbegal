@echo off
REM Jalankan Mbegal Web UI - buka http://localhost:8090
cd /d %~dp0
if not defined PORT set PORT=8090
REM Mode lokal: buka browser otomatis (set VDL_OPEN_BROWSER=0 untuk mematikan)
if not defined VDL_OPEN_BROWSER set VDL_OPEN_BROWSER=1
echo Mbegal Web: http://localhost:%PORT%
if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe web.py
) else (
  python web.py
)
pause
