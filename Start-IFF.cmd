@echo off
cd /d "%~dp0app\backend"
set "PYTHON=%CD%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=D:\UC-02\uc02-product-flow-explorer\backend\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
echo Starting IFF Intelligence. Keep this window open while using the app.
"%PYTHON%" launch_iff.py
if errorlevel 1 pause
