#!/usr/bin/env bash
set -euo pipefail

DIR="$HOME/Toz-Agent"

# Validate installation directory
if [[ ! -d "$DIR" ]]; then
    echo "Error: Toz installation not found at: $DIR"
    exit 1
fi

if [[ ! -w "$DIR" ]]; then
    echo "Error: No write permission for directory: $DIR"
    exit 1
fi

if [ ! -d "$DIR/.git" ] || [ ! -x "$DIR/.venv/bin/python" ]; then
    echo "Toz is not installed. Install it first:"
    echo "curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.sh | bash"
    exit 1
fi

git -C "$DIR" fetch origin
if [ -n "$(git -C "$DIR" status --porcelain)" ]; then
    STASH="toz-update-$(date +%Y%m%d-%H%M%S)"
    echo "Saving your local changes in git stash '$STASH'..."
    git -C "$DIR" stash push --include-untracked --message "$STASH"
    echo "Your changes are safe. Restore them later with: git -C \"$DIR\" stash pop"
fi
git -C "$DIR" reset --hard origin/main
cd "$DIR"

.venv/bin/python -m pip install --upgrade pip || .venv/bin/python -m pip install --index-url https://pypi.org/simple --upgrade pip
if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "The configured package index failed. Trying pypi.org..."
    .venv/bin/python -m pip install --index-url https://pypi.org/simple -r requirements.txt
fi

chmod +x launcher.py scripts/*.sh
mkdir -p "$HOME/.local/bin"
sed "s|__DIR__|$DIR|g" "$DIR/scripts/toz.sh" > "$HOME/.local/bin/toz"
chmod +x "$HOME/.local/bin/toz"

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

echo "Toz is updated. Restart the app to use the new version."
