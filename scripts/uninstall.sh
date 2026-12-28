#!/usr/bin/env bash
set -euo pipefail

DIR="$HOME/Toz-Agent"
BIN="$HOME/.local/bin/toz"
DESKTOP="$HOME/.local/share/applications/toz-agent.desktop"
YES=0

if [ "${1:-}" = "-y" ] || [ "${1:-}" = "--yes" ]; then
    YES=1
fi

if [ ! -e "$DIR" ] && [ ! -e "$BIN" ] && [ ! -e "$DESKTOP" ]; then
    echo "Toz is not installed."
    exit 0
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

if pgrep -f "$DIR/app.py" >/dev/null 2>&1; then
    pkill -f "$DIR/app.py" || true
    sleep 1
fi

rm -f "$BIN" "$DESKTOP"
rm -rf "$DIR"

echo "Toz is uninstalled."
