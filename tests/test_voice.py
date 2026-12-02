"""End-to-end voice test: macOS `say` speaks into a fake microphone, Mini's real listening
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
from mini.main import DATA, Assistant, load_config

# Tests must never write the real state.json (chart, recent activity, disk warning).
_real_save_state = Assistant.save_state
Assistant.save_state = lambda self, **changes: self.state.update(changes)
# The same apps on every Mac (and on CI): what's installed here mustn't change the results.
from mini.apps import AppIndex
INSTALLED = ["Adobe Photoshop 2026", "Adobe Premiere Pro 2026", "Visual Studio Code", "Brave Browser", "Spotify",
             "Finder", "Terminal", "Docker", "Safari", "Elgato Stream Deck"]
AppIndex.from_system = classmethod(lambda cls, aliases=None: cls(INSTALLED, aliases))
from mini.skills.reminders import parse_reminder
from mini import menus

# The app in front, faked: Photoshop-like menus (the real ones need Accessibility permission).
MENUS = [["Photoshop", "Settings…", "Export..."], ["File", "Save"], ["File", "Export", "Quick Export as PNG"],
         ["File", "Export", "Export As..."], ["Image", "Image Size..."], ["Photos", "Quit"]]
menus.front_menus = lambda max_age=5, ask=False: ("Photoshop", MENUS)

cfg = load_config()
if sys.platform != "darwin" or not (DATA / cfg["listen"]["model_path"]).exists():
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


def run(*parts, ai_on: bool = False, wait: float = 8, settle: float = 1.5) -> list[str]:
    """Play the parts into Mini's main loop; return the commands it handled."""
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

    sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=Mic,
                                                       query_devices=lambda *_, **__: {"name": "Fake mic"})
    c = load_config()
    c["features"].update(http=False, schedule=False, exports=False, disk=False, ai=ai_on)
    c["listen"]["max_seconds"] = wait
    c["wake"]["pause_in_calls"] = False     # a real call on this Mac would pause the wake word
    a = Assistant(c, dry_run=True)
    replied.clear()
    a.mac.say_quick = replied.append
    a.handle = lambda text: handled.append(text)
    t = threading.Thread(target=a.run, daemon=True)
    t.start()
    done.wait(60)
    time.sleep(settle)                  # let the last sentence finish
    return handled


fails = 0
replied: list[str] = []          # what it answered after the wake phrase ("Yes, sir?")


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("✓ " if ok else "✗ ") + name + ("" if ok else f"   got {got!r}, want {want!r}"))


check("wake + command in one breath", run(speech(f"{WAKE}, what time is it")), ["what time is it"])
check("wake + app", run(speech(f"{WAKE}, open photoshop")), ["open photoshop"])
check("wake + command in one breath: no 'Yes?' in between", replied, [])
check("wake alone, then the command", run(speech(WAKE), silence(1.0), speech("volume down")), ["volume down"])
check("wake alone: it answers first", len(replied), 1)
heard = run(speech(f"{WAKE}, remind me in ten minutes to check the export"))
r = parse_reminder(heard[0]) if heard else None
check("wake + reminder keeps the free words", r and (round((r.due - time.time()) / 60), r.message),
      (10, "check the export"))
heard = run(speech(f"{WAKE}, ask how tall is the eiffel tower"), ai_on=True)
check("'hey mini, ask …' in one go goes on as free text (for the AI)",
      bool(heard) and "eiffel" in heard[0] and not heard[0].startswith("hey"), True)
heard = run(speech("I really think the weather is nice today"), silence(0.15),
            speech(f"{WAKE}, ask how tall is the eiffel tower"), ai_on=True)
check("talk right before the wake word is cut off (never sent to the AI)",
      bool(heard) and "eiffel" in heard[0] and "weather" not in heard[0], True)
check("long pause after the wake word: asks again, then hears you",
      run(speech(WAKE), silence(4.5), speech("what time is it"), wait=3), ["what time is it"])
check("sound-alikes don't wake it (honey, hi mini, mini hey)",
      run(speech("honey, what time is it"), silence(1), speech("hi mini, open photoshop"), silence(1),
          speech("mini hey, what time is it")), [])
check("mode said naturally", run(speech(f"{WAKE}, let's go into chill mode")), ["let's go into chill mode"])
heard = run(speech(f"{WAKE}, click quick export as png"))
check("front app's menu item, said in full", heard, ["click quick export as png"])
heard = run(speech(WAKE), silence(1.0), speech("quick export"))
check("front app's menu item, start of its name (not 'quit photos')",
      bool(heard) and "quick export" in heard[0] and "photos" not in heard[0], True)
check("two commands in one sentence", run(speech(f"{WAKE}, what is the weather and close photoshop")),
      ["what is the weather and close photoshop"])
check("'close photoshop and spotify' (not 'open spotify')", run(speech(WAKE), silence(1.0), speech("close photoshop and spotify")),
      ["close photoshop and spotify"])
check("keeps listening after a command (no wake word)",
      run(speech(f"{WAKE}, open photoshop"), silence(1.5), speech("what time is it")), ["open photoshop", "what time is it"])
check("traffic question", run(speech(f"{WAKE}, how long to get home")), ["how long to get home"])
heard = run(speech(f"{WAKE}, where is the nearest supermarket"))
check("nearest place keeps the free word", bool(heard) and heard[0].endswith("supermarket"), True)
# settle: a busy Mac (Kokoro loading, other tests) falls behind real time; this isn't a timing test
heard = run(speech(WAKE), silence(1.0), speech("how tall is the eiffel tower"), ai_on=True, settle=8)
check("a question after the answer ('Yes?') goes to the AI", bool(heard) and "eiffel" in heard[0], True)
check("call talk: 'hey, many people came to the party' does nothing",
      run(speech("hey, many people came to the party"), ai_on=True), [])
check("call talk: 'hey Minnie, how are you doing' does nothing",
      run(speech("hey Minnie, how are you doing"), ai_on=True), [])
check("call talk: 'hey, me neither, I didn't see it' does nothing",
      run(speech("hey, me neither, I didn't see it", "Fred"), ai_on=True), [])
check("normal talk does nothing",
      run(speech("hey, how are you doing today? I think the computer is slow again."),
          silence(0.8), speech("Let's open the window, it's warm in here.")), [])

# Turn-taking: a sentence that stops on "the" waits for the rest; a finished one doesn't.
import queue as _queue
from mini.voice import Voice
q = _queue.Queue()
v = Voice(DATA / cfg["listen"]["model_path"], WAKE, 8, q, [], {}, use_grammar=False)
def free(*parts, **style):
    pcm = np.concatenate([*parts, silence(3)])
    blocks = [pcm[i:i + 512].reshape(-1, 1) for i in range(0, len(pcm), 512)]
    first = [bytes(b) for b in blocks[:len(blocks) // 3]]          # what was already heard
    for b in blocks[len(first):]:
        q.put(b)
    out = v.finish_sentence(first, apple=False, **style)
    with q.mutex:
        q.queue.clear()
    return out
check("thinking pause after 'the': waits for the rest",
      "london" in free(speech("can you tell me about the"), silence(1.0), speech("weather in london")), True)
check("finished sentence + same pause: not waited for",
      "london" in free(speech("can you tell me about paris"), silence(1.6), speech("weather in london")), False)
check("conversation: a short pause is waited for",
      "london" in free(speech("tell me about paris"), silence(1.2), speech("and the weather in london"), patient=True), True)

print(f"\nFAILS: {fails}")
sys.exit(fails > 0)
