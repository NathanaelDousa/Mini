#!/bin/bash
# Removes Mini from this Mac:  ./uninstall.sh  (Homebrew: mini-uninstall)  [--yes] [--keep-data]
# Always: stops Mini, removes Mini.app and its login item (and old launchd/brew services entries)
# and Mini's macOS permissions. Asks first about your data (settings, memory, reminders, models)
# and your API keys in the Keychain; --yes removes those without asking, --keep-data keeps them.
# A git checkout's own folder isn't deleted: remove it yourself. Homebrew: it ends with brew uninstall.
cd "$(dirname "$0")"
CODE="$PWD"
BREW=no
[ -f .homebrew ] && BREW=yes
DATA="${MINI_DATA:-$([ "$BREW" = yes ] && echo "$HOME/Library/Application Support/Mini" || echo "$CODE")}"
APP="$HOME/Applications/Mini.app"
YES=no; KEEP=no
[[ " $* " == *" --yes "* ]] && YES=yes
[[ " $* " == *" --keep-data "* ]] && KEEP=yes
ok() {   # ok "question": yes with --yes, otherwise asks (default no)
  [ "$YES" = yes ] && return 0
  [ -t 0 ] || return 1
  read -r -p "$1 [y/N] " answer
  [[ "$answer" =~ ^[yY] ]]
}

echo "▶ Stopping Mini..."
pkill -TERM -x Mini 2>/dev/null && sleep 1      # Mini.app stops the Mini it runs
pkill -f "python.* -m mini" 2>/dev/null          # one started in a terminal (./run.sh, mini)

echo "▶ Removing Mini.app, its login item and permissions..."
"$CODE/autostart.sh" off >/dev/null 2>&1         # also removes old launchd and brew services entries
tccutil reset All com.nathanaeldousa.mini >/dev/null 2>&1   # needs the app still there
rm -rf "$APP"

if [ "$KEEP" = no ] && ok "Delete the API keys Mini saved in the Keychain?"; then
  for p in claude deepseek openai; do
    for s in "mini-$p" "homebase-$p"; do
      security delete-generic-password -s "$s" >/dev/null 2>&1 && echo "  removed the $p key"
    done
  done
fi

if [ "$BREW" = yes ]; then
  if [ "$KEEP" = no ] && ok "Delete your settings, memory, reminders and models ($DATA)?"; then
    rm -rf "$DATA" && echo "  removed $DATA"
  else
    echo "  Kept $DATA"
  fi
  echo "▶ Removing the Homebrew package..."
  exec brew uninstall mini            # exec: this script is part of what gets removed
fi
echo "✅ Mini is removed. To remove everything else, delete this folder: $CODE"
