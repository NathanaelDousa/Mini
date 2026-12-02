"""The Kokoro voice module (the worker check only runs when Kokoro is installed)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

from mini.actions import Mac
from mini.skills import kokoro

# Kokoro failing falls back to the next voice, then the macOS voice: it always says something.
class Broken:
    label = "Kokoro"
    def speak(self, *args): raise RuntimeError("model gone")
spoken = []
km = Mac("Daniel", dry_run=False, voices=[Broken()])
km._stoppable = lambda cmd: spoken.append(tuple(cmd))
km.say("hello")
check("voice: Kokoro broken -> still speaks (backup)", spoken[0][:3], ("say", "-v", "Daniel"))

m = Assistant(load_config(), dry_run=True)
m.cfg["assistant"] |= {"tts": "piper", "kokoro_voice": "bm_george"}
check("only chosen with tts = kokoro, or for a sample", (kokoro.voice(m), kokoro.voice(m, "bm_george").label),
      (None, "Kokoro, George"))
try:
    kokoro.voice(m, "../../etc")
    check("a sample of an unknown voice is refused", "accepted", "refused")
except ValueError:
    check("a sample of an unknown voice is refused", "refused", "refused")

if kokoro.installed():                              # the realistic voice runs in its own process
    import os as _os, tempfile as _tf, time
    check("settings: a Kokoro voice", settings.check({"assistant": {"tts": "kokoro", "kokoro_voice": "bm_george"}}),
          {"assistant": {"tts": "kokoro", "kokoro_voice": "bm_george"}})
    kv = kokoro.KokoroVoice(kokoro.FOLDER, keep_seconds=2)
    wav_out = Path(_tf.mkdtemp()) / "k.wav"
    kv.wav("Yes?", wav_out)
    check("kokoro: makes speech in a worker process", wav_out.stat().st_size > 1000 and kv._worker.pid != _os.getpid(), True)
    time.sleep(3)
    check("kokoro: the worker quits when idle (all its memory back)", kv._worker.poll() is not None, True)
finish()
