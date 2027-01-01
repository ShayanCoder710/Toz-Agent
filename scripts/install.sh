#!/usr/bin/env bash
set -euo pipefail

REPO="https://github.com/ShayanCoder710/Toz-Agent.git"
DIR="$HOME/Toz-Agent"
OS="$(uname -s)"

# Validate installation directory
if [[ ! -d "$DIR" ]]; then
    echo "Creating installation directory: $DIR"
    mkdir -p "$DIR" || { echo "Failed to create directory: $DIR"; exit 1; }
fi

if [[ ! -w "$DIR" ]]; then
    echo "Error: No write permission for directory: $DIR"
    exit 1
fi

if ! command -v git >/dev/null 2>&1; then
    echo "git is required. Please install git first."
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required. Please install Python 3.10 or newer."
    exit 1
fi

if [ -d "$DIR/.git" ]; then
    if git -C "$DIR" fetch origin; then
        if [ -n "$(git -C "$DIR" status --porcelain)" ]; then
            STASH="toz-update-$(date +%Y%m%d-%H%M%S)"
            echo "Saving your local changes in git stash '$STASH'..."
            git -C "$DIR" stash push --include-untracked --message "$STASH" || true
        fi
        git -C "$DIR" reset --hard origin/main || echo "Warning: could not update the repository. Continuing with the current files."
    else
        echo "Warning: could not reach the repository. Continuing with the current files."
    fi
    if [ -x "$DIR/.venv/bin/python" ] && [ -f "$DIR/scripts/update.sh" ]; then
        exec bash "$DIR/scripts/update.sh"
    fi
elif [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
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

# Optional local image stack (Stable Diffusion). Off by default: the agent
# uses the server's image model, so no heavy AI libraries are needed.
# Enable with: TOZ_WITH_IMAGE=1 curl -fsSL ... | bash
if [ "${TOZ_WITH_IMAGE:-0}" = "1" ]; then
    echo "Installing the optional local image stack..."
    if [ "$OS" = "Linux" ]; then
        # CPU-only torch to avoid the multi-GB CUDA download
        .venv/bin/python -m pip install --index-url https://download.pytorch.org/whl/cpu torch \
            || .venv/bin/python -m pip install torch
    fi
    if ! .venv/bin/python -m pip install -r requirements-image.txt; then
        .venv/bin/python -m pip install --index-url https://pypi.org/simple -r requirements-image.txt
    fi
fi

chmod +x launcher.py scripts/*.sh 2>/dev/null || {
    echo "Warning: Could not set executable permissions on some files"
    chmod +x launcher.py || echo "Warning: Could not set executable permission on launcher.py"
    chmod +x scripts/*.sh || echo "Warning: Could not set executable permissions on scripts"
}
write_toz_bin() {
    mkdir -p "$HOME/.local/bin"
    sed "s|__DIR__|$DIR|g" "$DIR/scripts/toz.sh" > "$HOME/.local/bin/toz"
    chmod +x "$HOME/.local/bin/toz"
}
write_toz_bin

add_path_block() {
    local rc="$1"
    touch "$rc"
    if ! grep -q "# >>> Toz >>>" "$rc"; then
        {
            echo ""
            echo "# >>> Toz >>>"
            echo 'case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac'
            echo "# <<< Toz <<<"
        } >> "$rc"
    fi
}
add_path_block "$HOME/.bashrc"
add_path_block "$HOME/.zshrc"
add_path_block "$HOME/.bash_profile"

if [ "$OS" = "Darwin" ]; then
    APP="$HOME/Applications/Toz Agent.app"
    rm -rf "$APP"
    mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
    ICON_SRC="$DIR/static/images/icon.png"
    ICON_FILE="icon.png"
    if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
        TMP_DIR="$(mktemp -d)"
        ICONSET="$TMP_DIR/icon.iconset"
        mkdir -p "$ICONSET"
        for size in 16 32 128 256 512; do
            sips -z "$size" "$size" "$ICON_SRC" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
            double=$((size * 2))
            sips -z "$double" "$double" "$ICON_SRC" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
        done
        if iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/icon.icns" >/dev/null 2>&1; then
            ICON_FILE="icon.icns"
        else
            cp "$ICON_SRC" "$APP/Contents/Resources/icon.png"
        fi
        rm -rf "$TMP_DIR"
    else
        cp "$ICON_SRC" "$APP/Contents/Resources/icon.png"
    fi
    cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>Toz Agent</string>
    <key>CFBundleDisplayName</key>
    <string>Toz Agent</string>
    <key>CFBundleIdentifier</key>
    <string>com.toz.agent</string>
    <key>CFBundleVersion</key>
    <string>1.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleExecutable</key>
    <string>toz</string>
    <key>CFBundleIconFile</key>
    <string>$ICON_FILE</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
EOF
    cat > "$APP/Contents/MacOS/toz" <<EOF
#!/usr/bin/env bash
cd "$DIR" && exec ./.venv/bin/python launcher.py
EOF
    chmod +x "$APP/Contents/MacOS/toz"
fi

if [ "$OS" = "Linux" ]; then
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
Categories=Utility;Development;
StartupWMClass=TozAgent
EOF
    chmod +x "$HOME/.local/share/applications/toz-agent.desktop"
    if [ -d "$HOME/Desktop" ]; then
        cp "$HOME/.local/share/applications/toz-agent.desktop" "$HOME/Desktop/toz-agent.desktop"
        chmod +x "$HOME/Desktop/toz-agent.desktop"
        if command -v gio >/dev/null 2>&1; then
            gio set "$HOME/Desktop/toz-agent.desktop" metadata::trusted true >/dev/null 2>&1 || true
        fi
    fi
fi

echo ""
echo "Toz is installed."
echo "Run it with: toz"
if [ "$OS" = "Darwin" ]; then
    echo "Or open Toz Agent from Launchpad, Applications or Spotlight."
else
    echo "Or open Toz Agent from the applications menu or the Desktop."
fi
echo "Open a new terminal first so the toz command is found."
