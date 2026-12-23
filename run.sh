#!/bin/bash
set -e

# Скрипт можно запускать из любой папки: все пути считаются от его расположения,
# а не от текущего рабочего каталога.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -d "venv" ]; then
    echo "Setting up FRYVO environment..."
    python3 -m venv venv
fi

source venv/bin/activate

# Проверяем весь набор зависимостей, а не только prompt_toolkit: venv мог быть
# создан до появления новых пакетов или pip install мог прерваться на середине.
if ! python3 - <<'PY' 2>/dev/null
import PyQt6.QtWebEngineWidgets  # noqa: F401
import prompt_toolkit  # noqa: F401
import cryptography  # noqa: F401
PY
then
    echo "Installing dependencies..."
    pip install -r requirements.txt
fi

export PYTHONPATH="$SCRIPT_DIR"
exec python3 -m fryvo.cli "$@"
