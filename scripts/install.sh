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
    git -C "$DIR" pull --ff-only || echo "Warning: could not update the repository. Continuing with the current files."
elif [ -e "$DIR" ]; then
    echo "$DIR already exists and is not a git repository. Move it away and run again."
    exit 1
else
    git clone "$REPO" "$DIR"
fi

cd "$DIR"

if ! python3 -m venv .venv 2>/dev/null; then
    rm -rf .venv
    python3 -m venv --without-pip .venv
    curl -fsSL https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
    .venv/bin/python /tmp/get-pip.py
fi

.venv/bin/python -m pip install --upgrade pip || .venv/bin/python -m pip install --index-url https://pypi.org/simple --upgrade pip
if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "The configured package index failed. Trying pypi.org..."
    .venv/bin/python -m pip install --index-url https://pypi.org/simple -r requirements.txt
fi

chmod +x launcher.py
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/toz" <<EOF
#!/usr/bin/env bash
cd "$DIR" && exec ./.venv/bin/python launcher.py
EOF
chmod +x "$HOME/.local/bin/toz"

mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/toz-agent.desktop" <<EOF
[Desktop Entry]
Name=Toz Agent
Comment=Local AI agent
Exec=$DIR/.venv/bin/python $DIR/launcher.py
Path=$DIR
Icon=$DIR/static/images/icon.png
Terminal=false
Type=Application
Categories=Utility;
EOF
chmod +x "$HOME/.local/share/applications/toz-agent.desktop"

echo ""
echo "Toz is installed."
echo "Run it with: toz"
echo "Or open Toz Agent from the applications menu."