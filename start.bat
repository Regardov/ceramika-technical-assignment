@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Project Python was not found in .venv\Scripts.
    pause
    exit /b 1
)
set "PYTHONUTF8=1"
"%PYTHON%" -m app.main serve
if errorlevel 1 (
    pause
    exit /b 1
)
