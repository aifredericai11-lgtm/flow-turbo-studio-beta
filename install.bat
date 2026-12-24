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
echo Escolha a potencia inicial do motor:
echo   1^) Modo Normal          ^(Seguro / PACK-4, zero Atividade Incomum^)
echo   2^) Modo Mais Geracoes   ^(Equilibrado / 12x, ~100-120 videos/h^)
echo   3^) Modo Potencia Maxima ^(Conta e Risco / 23x Super-Batch^)
set "POWER_CHOICE=1"
set /p "POWER_CHOICE=Opcao [1/2/3, Enter=1]: "
if "%POWER_CHOICE%"=="" set "POWER_CHOICE=1"
python cli.py power --mode "%POWER_CHOICE%"

echo.
echo Running system doctor...
python cli.py doctor

echo.
echo Installation complete!
echo   1. Launch Chrome:  .venv\Scripts\python cli.py chrome --port 9225
echo   2. Start Server:   .venv\Scripts\python cli.py server
echo   3. Run Tests:      .venv\Scripts\python -m pytest -q
