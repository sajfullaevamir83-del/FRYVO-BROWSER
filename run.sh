#!/bin/bash
if [ ! -d "venv" ]; then
    echo "Setting up FORGE environment..."
    python3 -m venv venv
    source venv/bin/activate
    pip install PyQt6 PyQt6-WebEngine
else
    source venv/bin/activate
fi

export PYTHONPATH=$(pwd)
python3 -m forge.cli
