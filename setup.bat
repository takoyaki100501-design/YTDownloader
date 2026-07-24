@echo off
REM YTDownloader Pro v5.0 - Windows setup
echo == YTDownloader Pro v5.0 setup ==

where python >nul 2>&1
if errorlevel 1 (
    echo Python tidak ditemukan. Install Python 3.9+ dari python.org lalu coba lagi.
    pause
    exit /b 1
)

python -m venv venv
call venv\Scripts\activate.bat

pip install --upgrade pip
pip install -r requirements.txt

if not exist downloads mkdir downloads
if not exist temp mkdir temp

echo.
where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo PERINGATAN: ffmpeg tidak ditemukan di PATH.
    echo   Tanpa ffmpeg, hanya resolusi progresif native ^(biasanya 360p^) yang tersedia,
    echo   dan subtitle/konversi audio tidak akan berfungsi.
    echo   Unduh dari https://ffmpeg.org/download.html dan tambahkan ke PATH.
) else (
    echo ffmpeg terdeteksi: OK
)

echo.
echo Setup selesai. Jalankan aplikasi dengan run.bat
pause
