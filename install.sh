#!/bin/bash
# HOMEBASE installer for macOS (Apple Silicon). Run once: ./install.sh
set -e
cd "$(dirname "$0")"

echo "▶ Checking Python..."
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
  echo "  Python 3.11+ needed. Install it with:  brew install python"
  echo "  (no Homebrew yet? see https://brew.sh)"
  exit 1
fi

echo "▶ Creating virtual environment..."
python3 -m venv .venv
./.venv/bin/pip install --upgrade pip -q
./.venv/bin/pip install -r requirements.txt -q

MODEL=vosk-model-small-en-us-0.15
if [ ! -d "models/$MODEL" ]; then
  echo "▶ Downloading speech model (~40 MB)..."
  mkdir -p models
  curl -L -o "models/$MODEL.zip" "https://alphacephei.com/vosk/models/$MODEL.zip"
  unzip -q "models/$MODEL.zip" -d models && rm "models/$MODEL.zip"
fi

chmod +x run.sh autostart.sh
echo
echo "✅ Installed! Next steps:"
echo "   1. ./run.sh --calibrate    (clap a few times, set the threshold in config.toml)"
echo "   2. ./run.sh                (macOS will ask for microphone access: allow it)"
echo "   3. ./autostart.sh on       (start automatically when you log in)"
