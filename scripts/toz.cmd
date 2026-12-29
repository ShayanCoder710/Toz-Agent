@echo off
if /I "%~1"=="update" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "__DIR__\scripts\update.ps1"
    exit /b %ERRORLEVEL%
)
if /I "%~1"=="uninstall" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "__DIR__\scripts\uninstall.ps1" %2 %3 %4
    exit /b %ERRORLEVEL%
)
if /I "%~1"=="doctor" (
    "__DIR__\.venv\Scripts\python.exe" "__DIR__\scripts\doctor.py"
    exit /b %ERRORLEVEL%
)
cd /d "__DIR__"
"__DIR__\.venv\Scripts\pythonw.exe" launcher.py
