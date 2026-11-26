@echo off
REM Install Mbegal - Video Downloader (Windows)
cd /d %~dp0
echo == Install Mbegal ==
python --version >nul 2>&1 || (echo Python belum ada. Install dari https://www.python.org/downloads/ centang "Add to PATH". & pause & exit /b 1)
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -q --upgrade pip yt-dlp
echo.
echo Selesai! Cara pakai:
echo    mbegal.bat ^<link-video^>
echo    mbegal.bat ^<link-video^> -q 720
echo    mbegal.bat ^<link-video^> --audio
echo Catatan: ffmpeg perlu untuk gabung kualitas terbaik ^& MP3.
echo Download ffmpeg: https://www.gyan.dev/ffmpeg/builds/ lalu masukkan ke PATH.
pause
