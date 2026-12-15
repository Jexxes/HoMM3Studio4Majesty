@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" goto launch

echo Setting up HoMM3Studio4Majesty for first use...
where py >nul 2>nul
if errorlevel 1 goto try_python

py -3.13 -m venv .venv >nul 2>nul
if not errorlevel 1 goto venv_ok
py -3.12 -m venv .venv >nul 2>nul
if not errorlevel 1 goto venv_ok
py -3.14 -m venv .venv >nul 2>nul
if not errorlevel 1 goto venv_ok
py -3 -m venv .venv >nul 2>nul
if not errorlevel 1 goto venv_ok

:try_python
where python >nul 2>nul
if errorlevel 1 goto no_python
python -m venv .venv
if not errorlevel 1 goto venv_ok
goto venv_fail

:no_python
echo.
echo Python 3.12 - 3.14 was not found on this PC.
echo Please install Python 3.13 from https://www.python.org/downloads/
echo Check "Add python.exe to PATH" during setup, or use the standalone
echo HoMM3QuestInstaller.exe which includes an "Open Full Studio" button.
echo.
pause
exit /b 1

:venv_fail
echo Failed to create Python virtual environment.
pause
exit /b 1

:venv_ok
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 (
    echo Failed to install dependencies.
    pause
    exit /b 1
)

:launch
set PYTHONPATH=%~dp0src
start "" ".venv\Scripts\pythonw.exe" -m homm3studio4majesty gui
