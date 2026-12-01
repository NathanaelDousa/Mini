#!/bin/bash
# ./autostart.sh on   -> start Mini (and its menu bar icon, if built) automatically at login
# ./autostart.sh off  -> stop that
cd "$(dirname "$0")"
DIR="$(pwd)"
# The folder goes into XML (a plist): "&", "<" and ">" in its path must be escaped.
XDIR="$(printf '%s' "$DIR" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')"
PLIST="$HOME/Library/LaunchAgents/com.mini-assistant.assistant.plist"
MENU="$HOME/Library/LaunchAgents/com.mini-assistant.menu.plist"

if [ "$1" = "on" ]; then
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.mini-assistant.assistant</string>
  <key>ProgramArguments</key><array><string>$XDIR/run.sh</string></array>
  <key>WorkingDirectory</key><string>$XDIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$XDIR/mini.log</string>
  <key>StandardErrorPath</key><string>$XDIR/mini.log</string>
</dict></plist>
PL
  launchctl unload "$PLIST" 2>/dev/null || true
  launchctl load "$PLIST"
  echo "✅ Mini now starts at login. Log: $DIR/mini.log"
  if [ -d "$DIR/Mini.app" ]; then        # the menu bar icon too (not kept alive: Quit means quit)
    cat > "$MENU" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.mini-assistant.menu</string>
  <key>ProgramArguments</key><array><string>$XDIR/Mini.app/Contents/MacOS/Mini</string></array>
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
  echo "Mini autostart removed."
else
  echo "Usage: ./autostart.sh on|off"
fi
