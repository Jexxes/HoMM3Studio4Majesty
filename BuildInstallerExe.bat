@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment .venv not found. Please set up .venv first.
    exit /b 1
)

".venv\Scripts\python.exe" -m pip show pyinstaller >nul 2>nul
if errorlevel 1 (
    echo Installing PyInstaller into .venv...
    ".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.0"
    if errorlevel 1 exit /b 1
)

echo Building standalone HoMM3QuestInstaller.exe...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean HoMM3QuestInstaller.spec
if errorlevel 1 exit /b 1

echo.
echo Build succeeded:
echo   dist\HoMM3QuestInstaller\HoMM3QuestInstaller.exe
pause
