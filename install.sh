#!/usr/bin/env bash
set -euo pipefail

REPO="https://github.com/ShayanCoder710/Toz-Agent.git"
DIR="$HOME/Toz-Agent"

if ! command -v git >/dev/null 2>&1; then
    echo "git is required. Please install git first."
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required. Please install Python 3.10 or newer."
    exit 1
fi

if [ -d "$DIR/.git" ]; then
    git -C "$DIR" pull --ff-only
else
    git clone "$REPO" "$DIR"
fi

cd "$DIR"
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/toz" <<'EOF'
#!/usr/bin/env bash
cd "$HOME/Toz-Agent" && exec ./.venv/bin/python app.py
EOF
chmod +x "$HOME/.local/bin/toz"

echo ""
echo "Toz is installed."
echo "Run it with: toz"
echo "Then open http://127.0.0.1:7171"