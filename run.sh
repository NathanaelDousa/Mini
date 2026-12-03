#!/bin/bash
cd "$(dirname "$0")"
# A Homebrew install keeps the venv, models and settings out of the code folder (brew upgrade replaces it).
[ -f .homebrew ] && export MINI_DATA="${MINI_DATA:-$HOME/Library/Application Support/Mini}"

if [ "$1" = "--update" ]; then
  # Get the newest Mini: code, Python packages, the helpers that were built, Mini.app. Then restart.
  [ -f .homebrew ] && { echo "Installed with Homebrew: brew upgrade mini, then mini-setup"; exit 1; }
  set -e
  git pull --ff-only
  ./.venv/bin/pip install -q -r requirements.txt
  # The Python packages the features that are on need (their module.toml); downloads: ./install.sh
  pkgs=$(./.venv/bin/python -m mini.installer plan | awk '$1 == "pip" {print $2}')
  [ -z "$pkgs" ] || ./.venv/bin/pip install -q $pkgs
  # (Transcribe rebuilds itself when used: a rebuild makes macOS ask for its permission again.)
  for src in ui/Maps.swift ui/Menus.swift ui/Windows.swift ui/Calls.swift; do
    name=$(basename "$src" .swift | tr '[:upper:]' '[:lower:]')
    if [ -f "bin/mini-$name" ]; then     # only the ones in use; the rest build when first needed
      ./.venv/bin/python -c "from mini import helpers; helpers.build('$name')" || true
    fi
  done
  APP="$HOME/Applications/Mini.app"
  if [ -d "$APP" ]; then
    ./ui/build.sh                         # only rebuilt if it changed (keeps its permissions)
    pkill -TERM -x Mini && sleep 1        # Mini.app stops the Mini it runs…
    open "$APP"                           # …and starts the new one
    echo "✅ Updated and restarted."
  else
    echo "✅ Updated. If Mini is running in a terminal, stop it (Ctrl+C) and start it again: ./run.sh"
  fi
  exit 0
fi

# -u: unbuffered, so mini.log shows output right away under autostart
exec "${MINI_DATA:-.}/.venv/bin/python" -u -m mini "$@"
