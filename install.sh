#!/bin/bash
# Mini installer for macOS (Apple Silicon). Run once:
#   ./install.sh [--terminal | --ui] [--kokoro] [--claude]
set -e
cd "$(dirname "$0")"

# Download $1 to $2. -f: a 404 or server error fails (instead of saving the error page as the model),
# and the file only gets its real name once it's complete, so a broken download is retried next run.
fetch() {
  curl -fL --retry 2 -o "$2.part" "$1"
  mv "$2.part" "$2"
}

# Terminal only, or with the UI (menu bar icon + web panel)? Asked once, unless a flag says it.
UI=""
[[ " $* " == *" --ui "* ]] && UI=yes
[[ " $* " == *" --terminal "* ]] && UI=no
if [ -z "$UI" ]; then
  if [ -t 0 ]; then
    echo "How do you want to use Mini?"
    echo "  [u] with a menu bar icon + web panel (~12 MB extra RAM)"
    echo "  [t] terminal only (lightest)"
    read -r -p "Choose u or t [u]: " answer
    [[ "$answer" =~ ^[tT] ]] && UI=no || UI=yes
  else
    UI=no                                  # not interactive (a script): keep it minimal
  fi
fi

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
  fetch "https://alphacephei.com/vosk/models/$MODEL.zip" "models/$MODEL.zip"
  unzip -q "models/$MODEL.zip" -d models && rm "models/$MODEL.zip"
fi

# Natural Piper voice, on by default (skip with --no-piper). Other voices: https://rhasspy.github.io/piper-samples
PIPER_VOICE=en_US-lessac-medium
if [[ " $* " != *" --no-piper "* ]] && [ ! -f "models/piper/$PIPER_VOICE.onnx" ]; then
  echo "▶ Installing the Piper voice (~100 MB)..."
  ./.venv/bin/pip install piper-tts -q
  mkdir -p models/piper
  BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
  fetch "$BASE/$PIPER_VOICE.onnx.json" "models/piper/$PIPER_VOICE.onnx.json"
  fetch "$BASE/$PIPER_VOICE.onnx" "models/piper/$PIPER_VOICE.onnx"    # last: it's what the check above looks for
fi

# Optional: Kokoro, the realistic voice (~120 MB; heavier than Piper, chosen in Settings > Voice).
if [[ " $* " == *" --kokoro "* ]] && [ ! -f "models/kokoro/voices-v1.0.bin" ]; then
  echo "▶ Installing Kokoro, the realistic voice (~120 MB)..."
  ./.venv/bin/pip install kokoro-onnx -q
  mkdir -p models/kokoro
  BASE=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
  fetch "$BASE/kokoro-v1.0.int8.onnx" models/kokoro/kokoro-v1.0.int8.onnx
  fetch "$BASE/voices-v1.0.bin" models/kokoro/voices-v1.0.bin              # last: it's what the check above looks for
fi

# Optional: Claude as the AI ([ai] in config.toml). ChatGPT and DeepSeek need nothing extra.
if [[ " $* " == *" --claude "* ]]; then
  echo "▶ Installing the Anthropic SDK for Claude..."
  ./.venv/bin/pip install anthropic -q
fi

chmod +x run.sh autostart.sh ui/build.sh
if [ "$UI" = yes ]; then
  echo "▶ Building the menu bar app..."
  ./ui/build.sh || echo "  Couldn't build it (needs: xcode-select --install). Try again later with ./ui/build.sh"
fi

echo
echo "✅ Installed! Next steps:"
echo "   1. ./run.sh --calibrate    (clap, talk and type: shows what counts as a clap)"
echo "   2. ./run.sh                (macOS will ask for microphone access: allow it)"
[ "$UI" = yes ] && echo "      open Mini.app        (menu bar icon; the web panel is at http://127.0.0.1:8765)"
echo "   3. ./autostart.sh on       (start automatically when you log in)"
