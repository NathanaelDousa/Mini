#!/bin/bash
# Mini installer for macOS (Apple Silicon). Run once:
#   ./install.sh [--terminal | --ui] [--no-autostart] [--no-piper] [--claude] [--features news,maps,...] [--yes]
# Without --features it asks which features you want (a checklist from mini/skills/*/module.toml).
# With --features (or --yes, or from a script) it asks nothing, downloads included.
# With the UI (the default) Mini runs inside Mini.app (~/Applications), which starts at login
# (unless --no-autostart), and the dashboard opens when it's done.
set -e
cd "$(dirname "$0")"
CODE="$PWD"
# A Homebrew install keeps the venv, models and settings out of the code folder (brew upgrade replaces it).
[ -f .homebrew ] && export MINI_DATA="${MINI_DATA:-$HOME/Library/Application Support/Mini}"
if [ -n "$MINI_DATA" ]; then                 # the venv and models go there; the code stays here
  mkdir -p "$MINI_DATA"
  cd "$MINI_DATA"
  export PYTHONPATH="$CODE"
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

# Mini.app (menu bar icon, runs Mini, the permissions are Mini's) or terminal only? Asked once, unless a flag says it.
UI=""
[[ " $* " == *" --ui "* ]] && UI=yes
[[ " $* " == *" --terminal "* ]] && UI=no
if [ -z "$UI" ]; then
  if [ -t 0 ] && [ -z "$FEATURES" ] && [[ " $* " != *" --yes "* ]]; then
    echo "How do you want to use Mini?"
    echo "  [u] as an app: menu bar icon, dashboard, starts at login (~12 MB extra RAM)"
    echo "  [t] terminal only (lightest: you start it yourself)"
    read -r -p "Choose u or t [u]: " answer
    [[ "$answer" =~ ^[tT] ]] && UI=no || UI=yes
  else
    UI=yes
  fi
fi
AUTOSTART=on
[[ " $* " == *" --no-autostart "* ]] && AUTOSTART=off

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
model_ready() {
  local dir="$1" file
  for file in am/final.mdl conf/{mfcc,model}.conf graph/{Gr,HCLr}.fst \
    graph/disambig_tid.int graph/phones/word_boundary.int \
    ivector/{final.dubm,final.ie,final.mat,global_cmvn.stats,online_cmvn.conf,splice.conf}; do
    [ -s "$dir/$file" ] || return 1
  done
}
if ! model_ready "models/$MODEL"; then
  echo "▶ Mini needs the small speech model to hear you."
  ok_to_download "the speech model (~40 MB)" "alphacephei.com" || { echo "  Mini can't listen without it. Run ./install.sh again when you're ready."; exit 1; }
  mkdir -p models
  (
    staging=$(mktemp -d "models/.vosk.XXXXXX")
    trap 'rm -rf "$staging"' EXIT
    fetch "https://alphacephei.com/vosk/models/$MODEL.zip" "$staging/model.zip"
    unzip -q "$staging/model.zip" -d "$staging"
    if ! model_ready "$staging/$MODEL"; then
      echo "  The speech model archive is incomplete. Run setup again to retry." >&2
      exit 1
    fi
    mkdir -p "models/$MODEL"
    cp -R "$staging/$MODEL/." "models/$MODEL/"
  )
fi

# Features: a checklist from each skill's module.toml (or --features), saved to config.local.toml.
# Then what the chosen ones need: Python packages, and downloads (each asked about first).
# Voices and AI providers are modules too: --kokoro adds Kokoro, --claude the Anthropic SDK for Claude
# (ChatGPT, DeepSeek and Ollama need nothing extra), --no-piper leaves out Piper (then Mini uses the macOS voice).
ALSO=""; WITHOUT=""
[[ " $* " == *" --kokoro "* ]] && ALSO="kokoro"
[ -f models/kokoro/voices-v1.0.bin ] && ALSO="kokoro"     # already here (mini-setup --from): still needs its package
[[ " $* " == *" --claude "* ]] && ALSO="${ALSO:+$ALSO,}claude"
[[ " $* " == *" --no-piper "* ]] && WITHOUT="piper"
./.venv/bin/python -m mini.installer choose $FEATURES --also="$ALSO" --without="$WITHOUT"
plan=$(./.venv/bin/python -m mini.installer plan)
while read -r kind a b c d; do
  if [ "$kind" = pip ]; then
    ./.venv/bin/pip install -q "$a"
  elif [ "$kind" = get ] && [ ! -f "$b" ] && ok_to_download "$d" "$(echo "$c" | awk -F/ '{print $3}')"; then
    mkdir -p "$(dirname "$b")"
    fetch "$c" "$b" "$a"
  fi
done <<< "$plan"

APP="$HOME/Applications/Mini.app"
if [ "$UI" = yes ]; then
  echo "▶ Building Mini.app..."
  if "$CODE/ui/build.sh"; then
    "$CODE/autostart.sh" "$AUTOSTART" || true
    echo "▶ Starting Mini (allow the microphone for Mini when macOS asks)..."
    # An update: the Mini that Mini.app already runs is the old code (and its files may be gone).
    # Stop it and wait until it's quiet; the app starts the new one within seconds.
    if app=$(pgrep -x Mini) && pkill -TERM -P "$app" -f "[-]m mini$"; then
      for _ in $(seq 10); do
        curl -s -o /dev/null --max-time 1 http://127.0.0.1:8765/ || break
        sleep 1
      done
    fi
    open "$APP"
    # Up to 2 minutes: the first start waits for your answer to the microphone question.
    for _ in $(seq 120); do
      curl -s -o /dev/null --max-time 1 http://127.0.0.1:8765/ && break
      sleep 1
    done
    if curl -s -o /dev/null --max-time 1 http://127.0.0.1:8765/; then
      open http://127.0.0.1:8765
      echo
      echo "✅ Installed! The dashboard is open: follow “Set up Mini” there."
      echo "   Mini runs from the menu bar icon$([ "$AUTOSTART" = on ] && echo " and starts when you log in")."
      exit 0
    fi
    echo "  Mini didn't answer yet. Its log: ${MINI_DATA:-$PWD}/mini.log"
  else
    UI=no
    echo "  Couldn't build it (needs: xcode-select --install). Try again later with ./ui/build.sh"
  fi
fi

echo
echo "✅ Installed! Next steps:"
if [ -f "$CODE/.homebrew" ]; then
  echo "   1. mini --calibrate      (clap, talk and type: shows what counts as a clap)"
  echo "   2. mini                 (allow microphone access when macOS asks)"
  [ "$UI" = yes ] && echo "      or: open ~/Applications/Mini.app"
else
  echo "   1. ./run.sh --calibrate  (clap, talk and type: shows what counts as a clap)"
  echo "   2. ./run.sh              (allow microphone access when macOS asks)"
  [ "$UI" = yes ] && echo "      or: open ~/Applications/Mini.app"
fi
