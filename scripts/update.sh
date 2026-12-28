#!/usr/bin/env bash
set -euo pipefail

DIR="$HOME/Toz-Agent"

if [ ! -d "$DIR/.git" ] || [ ! -x "$DIR/.venv/bin/python" ]; then
    echo "Toz is not installed. Install it first:"
    echo "curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.sh | bash"
    exit 1
fi

git -C "$DIR" pull --ff-only
cd "$DIR"

.venv/bin/python -m pip install --upgrade pip || .venv/bin/python -m pip install --index-url https://pypi.org/simple --upgrade pip
if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "The configured package index failed. Trying pypi.org..."
    .venv/bin/python -m pip install --index-url https://pypi.org/simple -r requirements.txt
fi

chmod +x launcher.py

echo "Toz is updated. Restart the app to use the new version."
