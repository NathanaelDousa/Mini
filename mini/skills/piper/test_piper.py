"""The Piper voice module: which [assistant] tts picks it."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

from mini.skills import piper
from mini.helpers import ROOT

m = Assistant(load_config(), dry_run=True)
got = {}
for tts in ("auto", "piper", "kokoro", "none"):
    m.cfg["assistant"]["tts"] = tts
    got[tts] = piper.voice(m) is not None
model = ROOT / m.cfg["assistant"]["piper_voice"]
check("Piper speaks for auto and piper, and backs up Kokoro", got,
      {"auto": model.exists(), "piper": model.exists(), "kokoro": model.exists(), "none": False})
check("a sample always gets Piper (when its voice is there)", piper.voice(m, "") is not None, model.exists())
finish()
