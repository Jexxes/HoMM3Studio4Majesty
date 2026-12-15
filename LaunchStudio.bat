@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo Setting up HoMM3Studio4Majesty for first use...
    where py >nul 2>nul
    if %errorlevel%==0 (
        py -3.13 -m venv .venv 2>nul || py -3 -m venv .venv
    ) else (
        where python >nul 2>nul
        if errorlevel 1 (
            echo.
            echo Python 3.12 - 3.14 was not found on this PC.
            echo Please install Python 3.13 from https://www.python.org/downloads/
            echo (check "Add python.exe to PATH" during setup^) or use the standalone
            echo HoMM3QuestInstaller.exe (which includes an "Open Full Studio" button^).
            echo.
            pause
            exit /b 1
        )
        python -m venv .venv
    )
    if errorlevel 1 (
        echo Failed to create Python virtual environment.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -e .
    if errorlevel 1 (
        echo Failed to install dependencies.
        pause
        exit /b 1
    )
)

set PYTHONPATH=%~dp0src
start "" ".venv\Scripts\pythonw.exe" -m homm3studio4majesty gui
