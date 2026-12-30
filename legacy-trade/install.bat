@echo off
REM Scalp bot installer - SYSTEM-WIDE Python (no venv)
REM Run: install.bat

echo === Scalp bot installer ===
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Install Python 3.11 from https://www.python.org/downloads/
    exit /b 1
)

python --version
echo.

echo [1/3] Upgrading pip...
python -m pip install --upgrade pip

echo.
echo [2/3] Installing dependencies (3-5 min)...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: pip install failed
    exit /b 1
)

echo.
echo [3/3] Installing scalp package in editable mode...
python -m pip install -e .
if errorlevel 1 (
    echo ERROR: package install failed
    exit /b 1
)

echo.
echo === Install complete ===
echo.
echo Next steps:
echo   1. copy .env.example .env
echo   2. notepad .env  ^(fill MT5 + Telegram credentials^)
echo   3. Open MetaTrader 5 terminal and login to demo
echo   4. run.bat
echo.
