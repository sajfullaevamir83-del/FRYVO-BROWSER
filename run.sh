#!/bin/bash
if [ ! -d "venv" ]; then
    echo "Setting up FRYVO environment..."
    python3 -m venv venv
    source venv/bin/activate
    pip install PyQt6 PyQt6-WebEngine prompt_toolkit
else
    source venv/bin/activate
    # Подсветка ввода: доставляем, если окружение создано до её появления
    python3 -c "import prompt_toolkit" 2>/dev/null || pip install prompt_toolkit
fi

export PYTHONPATH=$(pwd)
python3 -m fryvo.cli
