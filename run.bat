@echo off
REM YTDownloader Pro v5.0 - Windows run
cd /d "%~dp0"
call venv\Scripts\activate.bat

set PORT=5000
set HOST=0.0.0.0

start "" http://127.0.0.1:%PORT%
python app.py
