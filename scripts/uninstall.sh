#!/usr/bin/env bash
set -euo pipefail

DIR="$HOME/Toz-Agent"
BIN="$HOME/.local/bin/toz"
DESKTOP="$HOME/.local/share/applications/toz-agent.desktop"
DESKTOP_FILE="$HOME/Desktop/toz-agent.desktop"
MAC_APP="$HOME/Applications/Toz Agent.app"
YES=0

# Validate paths before proceeding
if [[ ! -d "$DIR" ]]; then
    DIR=""
fi
if [[ ! -f "$BIN" ]]; then
    BIN=""
fi
if [[ ! -f "$DESKTOP" ]]; then
    DESKTOP=""
fi
if [[ ! -f "$DESKTOP_FILE" ]]; then
    DESKTOP_FILE=""
fi
if [[ ! -d "$MAC_APP" ]]; then
    MAC_APP=""
fi

if [[ -z "$DIR" && -z "$BIN" && -z "$DESKTOP" && -z "$MAC_APP" ]]; then
    echo "Toz is not installed."
    exit 0
fi

if [ "${1:-}" = "-y" ] || [ "${1:-}" = "--yes" ]; then
    YES=1
fi

if [ "$YES" -ne 1 ]; then
    if [ -r /dev/tty ]; then
        read -r -p "Remove Toz and all its data in $DIR? [y/N] " answer < /dev/tty
        case "$answer" in
            y|Y|yes|YES) ;;
            *) echo "Cancelled."; exit 0 ;;
        esac
    else
        echo "No terminal to ask for confirmation. Run again without a prompt: bash -s -- --yes"
        exit 1
    fi
fi

pkill -f "$DIR/app.py" >/dev/null 2>&1 || true
pkill -f "$DIR/launcher.py" >/dev/null 2>&1 || true
sleep 1

remove_path_block() {
    local rc="$1"
    [ -f "$rc" ] || return 0
    if grep -q "# >>> Toz >>>" "$rc"; then
        awk '/# >>> Toz >>>/{skip=1; next} /# <<< Toz <<</{skip=0; next} !skip{print}' "$rc" > "$rc.toz-tmp"
        mv "$rc.toz-tmp" "$rc"
    fi
}
remove_path_block "$HOME/.bashrc"
remove_path_block "$HOME/.zshrc"
remove_path_block "$HOME/.bash_profile"

rm -f "$BIN" "$DESKTOP" "$DESKTOP_FILE"
rm -rf "$MAC_APP" "$DIR"

echo "Toz is uninstalled."
