#!/bin/bash
# Builds the menu bar app: ./ui/build.sh  ->  HOMEBASE.app (needs Xcode Command Line Tools,
# which Homebrew already installs: xcode-select --install)
set -e
cd "$(dirname "$0")/.."
DIR="$(pwd)"
APP=HOMEBASE.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"
xcrun swiftc -O -o "$APP/Contents/MacOS/HOMEBASE" ui/HomebaseMenu.swift
cat > "$APP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>HOMEBASE</string>
  <key>CFBundleIdentifier</key><string>com.homebase.menu</string>
  <key>CFBundleExecutable</key><string>HOMEBASE</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>HomebaseDir</key><string>$DIR</string>
</dict></plist>
PL
codesign --force --sign - "$APP" >/dev/null 2>&1   # ad-hoc signature: required on Apple Silicon
echo "✅ Built $APP  (open it, or ./autostart.sh on to start it at login)"
