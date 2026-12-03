#!/bin/bash
# ./autostart.sh on   -> start Mini at login (Mini.app is a login item and runs Mini)
# ./autostart.sh off  -> stop that
APP="$HOME/Applications/Mini.app"

# Older versions started Mini with launchd agents (and `brew services`): those would run a second Mini.
for label in com.mini-assistant.assistant com.mini-assistant.menu homebrew.mxcl.mini; do
  if [ -f "$HOME/Library/LaunchAgents/$label.plist" ]; then
    launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
    rm -f "$HOME/Library/LaunchAgents/$label.plist"
  fi
done

case "$1" in
  on|off)
    [ -x "$APP/Contents/MacOS/Mini" ] || { echo "Mini.app isn't built yet: ./ui/build.sh"; exit 1; }
    "$APP/Contents/MacOS/Mini" --login "$1" ;;
  *) echo "Usage: ./autostart.sh on|off"; exit 1 ;;
esac
