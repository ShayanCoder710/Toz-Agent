@echo off
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0launcher.py"
timeout /t 2 >nul
start "" "http://127.0.0.1:7171"