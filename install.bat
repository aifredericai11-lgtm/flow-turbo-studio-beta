@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo [Flow Studio Kit] Setting up standalone environment...

if not exist ".venv" (
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Failed to create .venv. Make sure Python 3.10+ is installed.
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e . --no-deps

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo Created .env from .env.example
)

echo.
echo Running system doctor...
python cli.py doctor

echo.
echo Installation complete!
echo   1. Launch Chrome:  .venv\Scripts\python cli.py chrome --port 9225
echo   2. Start Server:   .venv\Scripts\python cli.py server
echo   3. Run Tests:      .venv\Scripts\python -m pytest -q
