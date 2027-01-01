@echo off
setlocal enabledelayedexpansion

:: Validate directory path
set "DIR=__DIR__"
if not exist "%DIR%" (
    echo Error: Installation directory not found: %DIR%
    exit /b 1
)
if "%DIR%" == "" (
    echo Error: Invalid installation directory
    exit /b 1
)
if "%~1"=="" goto :start
if /I "%~1"=="help" goto :help
if /I "%~1"=="--help" goto :help
if /I "%~1"=="-h" goto :help
if /I "%~1"=="update" goto :update
if /I "%~1"=="uninstall" goto :uninstall
if /I "%~1"=="doctor" goto :doctor
if /I "%~1"=="voice" goto :voice
echo Unknown command: %~1
echo.
call :usage
exit /b 1

:start
cd /d "__DIR__"
"__DIR__\.venv\Scripts\pythonw.exe" launcher.py
exit /b

:update
powershell -NoProfile -ExecutionPolicy Bypass -File "__DIR__\scripts\update.ps1"
exit /b

:uninstall
powershell -NoProfile -ExecutionPolicy Bypass -File "__DIR__\scripts\uninstall.ps1" %2 %3 %4
exit /b

:doctor
"__DIR__\.venv\Scripts\python.exe" "__DIR__\scripts\doctor.py"
exit /b

:voice
"__DIR__\.venv\Scripts\python.exe" "__DIR__\scripts\voice_models.py" %2 %3 %4
exit /b

:help
call :usage
exit /b 0

:usage
echo Toz Agent
echo.
echo Usage: toz [command]
echo.
echo Commands:
echo   toz            Start Toz and open the browser
echo   toz help       Show this help
echo   toz update     Update Toz to the latest version
echo   toz doctor     Check the tools Toz needs
echo   toz voice      Download the small voice models (fa and en)
echo   toz uninstall  Remove Toz and all its data
exit /b 0
