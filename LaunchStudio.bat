@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Virtual environment not found. See README.md Quick Start to create .venv.
    pause
    exit /b 1
)
set PYTHONPATH=%~dp0src
start "" ".venv\Scripts\pythonw.exe" -m homm3studio4majesty gui
