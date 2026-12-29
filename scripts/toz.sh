#!/usr/bin/env bash
DIR="__DIR__"

case "${1:-}" in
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
esac

cd "$DIR" && exec ./.venv/bin/python launcher.py
