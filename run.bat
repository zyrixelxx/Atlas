@echo off
setlocal
cd /d "%~dp0"
title Assistant
if not exist ".tmp" mkdir ".tmp"
set "TMP=%CD%\.tmp"
set "TEMP=%TMP%"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys;sys.exit(sys.version_info[:2]!=(3,12))" >nul 2>&1
if not errorlevel 1 goto ready
py -3.12 -m venv .venv 2>nul
if errorlevel 1 call python -m venv .venv
if errorlevel 1 goto fail
:ready
"%PY%" app\bootstrap.py %*
if errorlevel 1 goto fail
if /i "%~1"=="--check" exit /b 0
"%PY%" main.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Assistant failed to start. Check Python 3.12 and the messages above.
if "%~1"=="" pause
exit /b 1
