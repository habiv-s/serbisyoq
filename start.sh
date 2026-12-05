#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ -f ".venv/Scripts/python.exe" ]; then
    VENV_PY=".venv/Scripts/python.exe"
    VENV_ACTIVATE=".venv/Scripts/activate"
elif [ -f ".venv/bin/python" ]; then
    VENV_PY=".venv/bin/python"
    VENV_ACTIVATE=".venv/bin/activate"
else
    echo "Creating virtual environment in .venv..."
    PYTHON_CMD="python3"
    if ! command -v python3 >/dev/null 2>&1; then
        PYTHON_CMD="python"
    fi
    "$PYTHON_CMD" -m venv .venv

    if [ -f ".venv/Scripts/python.exe" ]; then
        VENV_PY=".venv/Scripts/python.exe"
        VENV_ACTIVATE=".venv/Scripts/activate"
    else
        VENV_PY=".venv/bin/python"
        VENV_ACTIVATE=".venv/bin/activate"
    fi

    echo "Installing dependencies from requirements.txt..."
    "$VENV_PY" -m pip install --upgrade pip
    "$VENV_PY" -m pip install -r requirements.txt
fi

# shellcheck disable=SC1090
source "$VENV_ACTIVATE"
echo "Starting SerbisyoQ..."
python run.py
