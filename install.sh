#!/bin/bash
# HOMEBASE installer for macOS (Apple Silicon). Run once: ./install.sh [--no-piper] [--claude]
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

# Natural Piper voice, on by default (skip with --no-piper). Other voices: https://rhasspy.github.io/piper-samples
PIPER_VOICE=en_US-lessac-medium
if [[ " $* " != *" --no-piper "* ]] && [ ! -f "models/piper/$PIPER_VOICE.onnx" ]; then
  echo "▶ Installing the Piper voice (~100 MB)..."
  ./.venv/bin/pip install piper-tts -q
  mkdir -p models/piper
  BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
  curl -L -o "models/piper/$PIPER_VOICE.onnx" "$BASE/$PIPER_VOICE.onnx"
  curl -L -o "models/piper/$PIPER_VOICE.onnx.json" "$BASE/$PIPER_VOICE.onnx.json"
fi

# Optional: Claude as the AI ([ai] in config.toml). ChatGPT and DeepSeek need nothing extra.
if [[ " $* " == *" --claude "* ]]; then
  echo "▶ Installing the Anthropic SDK for Claude..."
  ./.venv/bin/pip install anthropic -q
fi

chmod +x run.sh autostart.sh
echo
echo "✅ Installed! Next steps:"
echo "   1. ./run.sh --calibrate    (clap a few times, set the threshold in config.toml)"
echo "   2. ./run.sh                (macOS will ask for microphone access: allow it)"
echo "   3. ./autostart.sh on       (start automatically when you log in)"
