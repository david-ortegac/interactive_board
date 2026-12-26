#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
PORT="${PORT:-8765}"
HOST="${HOST:-127.0.0.1}"

echo "=================================================="
echo "  Tablero Interactivo (Videobeam + Webcam)"
echo "  Abre en tu navegador: http://${HOST}:${PORT}"
echo "=================================================="

if command -v uv >/dev/null 2>&1; then
  exec uv run uvicorn backend.main:app --host "$HOST" --port "$PORT"
elif [ -x ".venv/bin/python" ]; then
  exec .venv/bin/python -m uvicorn backend.main:app --host "$HOST" --port "$PORT"
else
  echo "Instala 'uv' (https://docs.astral.sh/uv/) o crea un entorno virtual Python 3.12 con las dependencias de pyproject.toml."
  exit 1
fi
