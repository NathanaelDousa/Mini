#!/bin/bash
# ./autostart.sh on   -> start HOMEBASE (and its menu bar icon, if built) automatically at login
# ./autostart.sh off  -> stop that
cd "$(dirname "$0")"
DIR="$(pwd)"
PLIST="$HOME/Library/LaunchAgents/com.homebase.assistant.plist"
MENU="$HOME/Library/LaunchAgents/com.homebase.menu.plist"

if [ "$1" = "on" ]; then
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.homebase.assistant</string>
  <key>ProgramArguments</key><array><string>$DIR/run.sh</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/homebase.log</string>
  <key>StandardErrorPath</key><string>$DIR/homebase.log</string>
</dict></plist>
PL
  launchctl unload "$PLIST" 2>/dev/null || true
  launchctl load "$PLIST"
  echo "✅ HOMEBASE now starts at login. Log: $DIR/homebase.log"
  if [ -d "$DIR/HOMEBASE.app" ]; then        # the menu bar icon too (not kept alive: Quit means quit)
    cat > "$MENU" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.homebase.menu</string>
  <key>ProgramArguments</key><array><string>$DIR/HOMEBASE.app/Contents/MacOS/HOMEBASE</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PL
    launchctl unload "$MENU" 2>/dev/null || true
    launchctl load "$MENU"
    echo "✅ The menu bar icon starts at login too."
  fi
elif [ "$1" = "off" ]; then
  launchctl unload "$PLIST" "$MENU" 2>/dev/null || true
  rm -f "$PLIST" "$MENU"
  echo "HOMEBASE autostart removed."
else
  echo "Usage: ./autostart.sh on|off"
fi
