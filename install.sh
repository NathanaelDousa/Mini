#!/bin/bash
# Mini installer for macOS (Apple Silicon). Run once:
#   ./install.sh [--terminal | --ui] [--kokoro] [--claude] [--features news,maps,...] [--yes]
# Without --features it asks which features you want (a checklist from mini/skills/*/module.toml).
# With --features (or --yes, or from a script) it asks nothing, downloads included.
set -e
cd "$(dirname "$0")"
CODE="$PWD"
# A Homebrew install keeps the venv, models and settings out of the code folder (brew upgrade replaces it).
[ -f .homebrew ] && export MINI_DATA="${MINI_DATA:-$HOME/Library/Application Support/Mini}"
if [ -n "$MINI_DATA" ]; then                 # the venv and models go there; the code stays here
  mkdir -p "$MINI_DATA" && cd "$MINI_DATA" && export PYTHONPATH="$CODE"
fi

# Download $1 to $2. -f: a 404 or server error fails (instead of saving the error page as the model),
# and the file only gets its real name once it's complete (and its checksum, $3, matches if given),
# so a broken download is retried next run.
fetch() {
  curl -fL --retry 2 -o "$2.part" "$1"
  if [ -n "$3" ] && ! echo "$3  $2.part" | shasum -a 256 -c - >/dev/null; then
    rm -f "$2.part"; echo "  $2: the download doesn't match its checksum, so it wasn't kept."; return 1
  fi
  mv "$2.part" "$2"
}

# --features a,b or --features=a,b: which features to turn on (the rest off), without asking.
FEATURES=""
ARGS=("$@")
for i in "${!ARGS[@]}"; do
  case "${ARGS[$i]}" in
    --features=*) FEATURES="--features=${ARGS[$i]#--features=}" ;;
    --features) FEATURES="--features=${ARGS[$((i + 1))]}" ;;
  esac
done
# Ask before each download, unless told not to (or there's no one to ask).
ASK=no
[ -t 0 ] && [ -z "$FEATURES" ] && [[ " $* " != *" --yes "* ]] && ASK=yes
# ok_to_download "what (size)" "host": yes unless you say no.
ok_to_download() {
  [ "$ASK" = no ] && return 0
  read -r -p "  Download $1 from $2? [Y/n] " answer </dev/tty
  [[ ! "$answer" =~ ^[nN] ]]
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
./.venv/bin/pip install -r "$CODE/requirements.txt" -q

MODEL=vosk-model-small-en-us-0.15
if [ ! -d "models/$MODEL" ]; then
  echo "▶ Mini needs the small speech model to hear you."
  ok_to_download "the speech model (~40 MB)" "alphacephei.com" || { echo "  Mini can't listen without it. Run ./install.sh again when you're ready."; exit 1; }
  mkdir -p models
  fetch "https://alphacephei.com/vosk/models/$MODEL.zip" "models/$MODEL.zip"
  unzip -q "models/$MODEL.zip" -d models && rm "models/$MODEL.zip"
fi

# Natural Piper voice, on by default (skip with --no-piper). Other voices: https://rhasspy.github.io/piper-samples
PIPER_VOICE=en_US-lessac-medium
if [[ " $* " != *" --no-piper "* ]] && [ ! -f "models/piper/$PIPER_VOICE.onnx" ] \
   && ok_to_download "the natural Piper voice (~100 MB; without it Mini uses the macOS voice)" "huggingface.co"; then
  echo "▶ Installing the Piper voice (~100 MB)..."
  ./.venv/bin/pip install piper-tts -q
  mkdir -p models/piper
  BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
  fetch "$BASE/$PIPER_VOICE.onnx.json" "models/piper/$PIPER_VOICE.onnx.json"
  fetch "$BASE/$PIPER_VOICE.onnx" "models/piper/$PIPER_VOICE.onnx"    # last: it's what the check above looks for
fi
# A voice already here (copied by mini-setup --from, or a new venv) still needs its package.
[ -f "models/piper/$PIPER_VOICE.onnx" ] && ./.venv/bin/pip install piper-tts -q

# Optional: Kokoro, the realistic voice (~120 MB; heavier than Piper, chosen in Settings > Voice).
if [[ " $* " == *" --kokoro "* ]] && [ ! -f "models/kokoro/voices-v1.0.bin" ] \
   && ok_to_download "Kokoro, the realistic voice (~120 MB)" "github.com"; then
  echo "▶ Installing Kokoro, the realistic voice (~120 MB)..."
  ./.venv/bin/pip install kokoro-onnx -q
  mkdir -p models/kokoro
  BASE=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
  fetch "$BASE/kokoro-v1.0.int8.onnx" models/kokoro/kokoro-v1.0.int8.onnx
  fetch "$BASE/voices-v1.0.bin" models/kokoro/voices-v1.0.bin              # last: it's what the check above looks for
fi
[ -f models/kokoro/voices-v1.0.bin ] && ./.venv/bin/pip install kokoro-onnx -q

# Optional: Claude as the AI ([ai] in config.toml). ChatGPT and DeepSeek need nothing extra.
if [[ " $* " == *" --claude "* ]]; then
  echo "▶ Installing the Anthropic SDK for Claude..."
  ./.venv/bin/pip install anthropic -q
fi

# Features: a checklist from each skill's module.toml (or --features), saved to config.local.toml.
# Then what the chosen ones need: Python packages, and downloads (each asked about first).
./.venv/bin/python -m mini.installer choose $FEATURES
while read -r kind a b c d; do
  if [ "$kind" = pip ]; then
    ./.venv/bin/pip install -q "$a"
  elif [ "$kind" = get ] && [ ! -f "$b" ] && ok_to_download "$d" "$(echo "$c" | awk -F/ '{print $3}')"; then
    mkdir -p "$(dirname "$b")"
    fetch "$c" "$b" "$a"
  fi
done < <(./.venv/bin/python -m mini.installer plan)

chmod +x "$CODE/run.sh" "$CODE/autostart.sh" "$CODE/ui/build.sh"
if [ "$UI" = yes ]; then
  echo "▶ Building the menu bar app..."
  "$CODE/ui/build.sh" || echo "  Couldn't build it (needs: xcode-select --install). Try again later with ./ui/build.sh"
fi

echo
echo "✅ Installed! Next steps:"
echo "   1. ./run.sh --calibrate    (clap, talk and type: shows what counts as a clap)"
echo "   2. ./run.sh                (macOS will ask for microphone access: allow it)"
[ "$UI" = yes ] && echo "      open Mini.app        (menu bar icon; the web panel is at http://127.0.0.1:8765)"
echo "   3. ./autostart.sh on       (start automatically when you log in)"
