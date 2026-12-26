@echo off
setlocal
cd /d "%~dp0"
set PORT=8765
set HOST=127.0.0.1

echo ==================================================
echo   Tablero Interactivo (Videobeam + Webcam)
echo   Abre en tu navegador: http://%HOST%:%PORT%
echo ==================================================

where uv >nul 2>nul
if %ERRORLEVEL%==0 (
  uv run uvicorn backend.main:app --host %HOST% --port %PORT%
) else if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe -m uvicorn backend.main:app --host %HOST% --port %PORT%
) else (
  echo Instala uv ^(https://docs.astral.sh/uv/^) o crea un venv con Python 3.12 e instala pyproject.toml.
  pause
  exit /b 1
)
