"""End-to-end voice test: macOS `say` speaks into a fake microphone, HOMEBASE's real listening
loop (wake word -> command) runs on it. Needs macOS and the speech model (./install.sh).

  python3 tests/test_voice.py          (via ./.venv/bin/python)
"""
import subprocess
import sys
import tempfile
import threading
import time
import types
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from homebase.main import ROOT, Assistant, load_config
from homebase.reminders import parse_reminder

cfg = load_config()
if sys.platform != "darwin" or not (ROOT / cfg["listen"]["model_path"]).exists():
    sys.exit("skipped: needs macOS and the speech model")

TMP = Path(tempfile.mkdtemp())
WAKE = cfg["wake"]["phrase"]


def speech(text: str, voice: str = "Daniel") -> np.ndarray:
    p = TMP / f"{abs(hash((text, voice)))}.wav"
    subprocess.run(["say", "-v", voice, "-o", str(p), "--data-format=LEI16@16000", text], check=True, timeout=30)
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def silence(seconds: float) -> np.ndarray:
    return (np.random.default_rng(0).normal(0, 60, int(16000 * seconds))).astype(np.int16)


def run(*parts) -> list[str]:
    """Play the parts into HOMEBASE's main loop; return the commands it handled."""
    audio = np.concatenate([silence(0.5), *parts, silence(2.5)])
    handled, done = [], threading.Event()

    class Mic:
        def __init__(self, callback, **_):
            self.cb = callback

        def __enter__(self):
            def play():                 # in real time, like a microphone
                start = time.time()
                for n, i in enumerate(range(0, len(audio) - 512, 512)):
                    time.sleep(max(0.0, start + n * 512 / 16000 - time.time()))
                    self.cb(audio[i:i + 512].reshape(-1, 1), 512, None, None)
                done.set()
            threading.Thread(target=play, daemon=True).start()

        def __exit__(self, *_):
            pass

    sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=Mic)
    c = load_config()
    c["features"].update(http=False, schedule=False, exports=False, disk=False)
    a = Assistant(c, dry_run=True)
    a.mac.beep = lambda: None
    a.handle = lambda text: handled.append(text)
    t = threading.Thread(target=a.run, daemon=True)
    t.start()
    done.wait(60)
    time.sleep(1.5)                     # let the last sentence finish
    return handled


fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("✓ " if ok else "✗ ") + name + ("" if ok else f"   got {got!r}, want {want!r}"))


check("wake + command in one breath", run(speech(f"{WAKE}, what time is it")), ["what time is it"])
check("wake + app", run(speech(f"{WAKE}, open photoshop")), ["open photoshop"])
check("wake alone, then the command", run(speech(WAKE), silence(1.0), speech("volume down")), ["volume down"])
heard = run(speech(f"{WAKE}, remind me in ten minutes to check the export"))
r = parse_reminder(heard[0]) if heard else None
check("wake + reminder keeps the free words", r and (round((r.due - time.time()) / 60), r.message),
      (10, "check the export"))
check("normal talk does nothing",
      run(speech("hey, how are you doing today? I think the computer is slow again."),
          silence(0.8), speech("Let's open the window, it's warm in here.")), [])

print(f"\nFAILS: {fails}")
sys.exit(fails > 0)
