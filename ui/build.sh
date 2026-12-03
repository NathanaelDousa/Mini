#!/bin/bash
# Builds Mini.app, the menu bar app that runs Mini: ./ui/build.sh  ->  ~/Applications/Mini.app
# (needs Xcode Command Line Tools, which Homebrew already installs: xcode-select --install)
# macOS remembers the microphone and automation permissions for this exact app at this exact place,
# so it stays in ~/Applications and is only rebuilt (and re-signed) when its source or the Mini
# folder changed: an update that doesn't touch it keeps the permissions.
set -e
cd "$(dirname "$0")/.."
DIR="$(pwd)"               # Homebrew: .../opt/mini/libexec, which stays the same across upgrades
# The folder goes into XML (a plist): "&", "<" and ">" in its path must be escaped.
XDIR="$(printf '%s' "$DIR" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')"
APP="$HOME/Applications/Mini.app"
SOURCE="$( { cat ui/MiniMenu.swift ui/build.sh assets/mini-logo.png; echo "$DIR"; } | shasum -a 256 | cut -c1-16)"

# Where older versions put it: one Mini.app is enough.
for old in "$DIR/Mini.app" "${MINI_DATA:-/nonexistent}/Mini.app"; do
  [ -d "$old" ] && rm -rf "$old"
done

if [ "$(/usr/libexec/PlistBuddy -c 'Print :MiniSource' "$APP/Contents/Info.plist" 2>/dev/null)" = "$SOURCE" ]; then
  echo "✅ $APP is up to date"
  exit 0
fi

NEW="$(mktemp -d)/Mini.app"          # built aside, so a failed build leaves the old app working
mkdir -p "$NEW/Contents/MacOS"
xcrun swiftc -O -o "$NEW/Contents/MacOS/Mini" ui/MiniMenu.swift
# The app icon: the Mini logo (the panel's too), at the sizes Finder and System Settings ask for.
ICONSET="$(dirname "$NEW")/Mini.iconset"
mkdir -p "$ICONSET" "$NEW/Contents/Resources"
for n in 16 32 128 256; do
  sips -z $n $n assets/mini-logo.png --out "$ICONSET/icon_${n}x${n}.png" >/dev/null
  sips -z $((n * 2)) $((n * 2)) assets/mini-logo.png --out "$ICONSET/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$NEW/Contents/Resources/Mini.icns"
cat > "$NEW/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Mini</string>
  <key>CFBundleIdentifier</key><string>com.nathanaeldousa.mini</string>
  <key>CFBundleExecutable</key><string>Mini</string>
  <key>CFBundleIconFile</key><string>Mini</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSMicrophoneUsageDescription</key><string>Mini listens for your claps and for “hey mini”. Speech is recognized on this Mac.</string>
  <key>NSAppleEventsUsageDescription</key><string>Mini opens, quits and controls apps when you ask it to.</string>
  <key>NSRemindersUsageDescription</key><string>Mini can add your reminders to the Reminders app.</string>
  <key>MiniDir</key><string>$XDIR</string>
  <key>MiniSource</key><string>$SOURCE</string>
</dict></plist>
PL
codesign --force --sign - "$NEW" >/dev/null 2>&1   # ad-hoc signature: required on Apple Silicon

pkill -TERM -x Mini 2>/dev/null && sleep 1 || true  # the old one (and the Mini it runs) stops first
mkdir -p "$HOME/Applications"
rm -rf "$APP"
mv "$NEW" "$APP"
echo "✅ Built $APP"
