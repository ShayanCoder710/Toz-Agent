#!/usr/bin/env bash
set -euo pipefail

# Validate directory path
DIR="__DIR__"
if [[ ! -d "$DIR" ]]; then
    echo "Error: Installation directory not found: $DIR"
    exit 1
fi
if [[ "$DIR" != *"Toz-Agent" ]]; then
    echo "Error: Invalid installation directory"
    exit 1
fi

usage() {
    cat <<'EOF'
Toz Agent

Usage: toz [command]

Commands:
  toz            Start Toz and open the browser
  toz help       Show this help
  toz update     Update Toz to the latest version
  toz doctor     Check the tools Toz needs
  toz voice      Download the small voice models (fa and en)
  toz uninstall  Remove Toz and all its data
EOF
}

case "${1:-}" in
    "")
        cd "$DIR" && exec ./.venv/bin/python launcher.py
        ;;
    help|--help|-h)
        usage
        exit 0
        ;;
    update)
        if [ -f "$DIR/scripts/update.sh" ]; then
            exec bash "$DIR/scripts/update.sh"
        fi
        echo "Toz is not installed."
        exit 1
        ;;
    uninstall)
        shift
        if [ -f "$DIR/scripts/uninstall.sh" ]; then
            exec bash -s -- "$@" < "$DIR/scripts/uninstall.sh"
        fi
        echo "Toz is not installed."
        exit 0
        ;;
    doctor)
        if [ -x "$DIR/.venv/bin/python" ] && [ -f "$DIR/scripts/doctor.py" ]; then
            exec "$DIR/.venv/bin/python" "$DIR/scripts/doctor.py"
        fi
        echo "Toz is not installed."
        exit 1
        ;;
    voice)
        if [ -x "$DIR/.venv/bin/python" ] && [ -f "$DIR/scripts/voice_models.py" ]; then
            exec "$DIR/.venv/bin/python" "$DIR/scripts/voice_models.py" "${@:2}"
        fi
        echo "Toz is not installed."
        exit 1
        ;;
    *)
        echo "Unknown command: $1"
        echo ""
        usage
        exit 1
        ;;
esac
