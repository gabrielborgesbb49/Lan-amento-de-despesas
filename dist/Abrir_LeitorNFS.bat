@echo off
setlocal
cd /d "%~dp0LeitorNFS"
start "" "LeitorNFS.exe"
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:5000"
