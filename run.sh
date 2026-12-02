#!/bin/bash
cd "$(dirname "$0")"

if [ "$1" = "--update" ]; then
  # Get the newest Mini: code, Python packages, the helpers that were built, Mini.app. Then restart.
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
  if [ -d Mini.app ]; then
    ./ui/build.sh
    if pgrep -x Mini >/dev/null; then killall Mini; open Mini.app; fi
  fi
  if launchctl list com.mini-assistant.assistant >/dev/null 2>&1; then
    launchctl kickstart -k "gui/$(id -u)/com.mini-assistant.assistant"
    echo "✅ Updated and restarted."
  else
    echo "✅ Updated. If Mini is running in a terminal, stop it (Ctrl+C) and start it again: ./run.sh"
  fi
  exit 0
fi

# -u: unbuffered, so mini.log shows output right away under autostart
exec ./.venv/bin/python -u -m mini "$@"
