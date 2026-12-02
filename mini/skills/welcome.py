"""Welcome: when a clap wakes the Mac after a while away, a sound, the greeting and your apps ([welcome])."""
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FEATURE = "welcome"


def woken(a) -> None:
    w = a.cfg.get("welcome", {})
    if time.time() - a.last_active <= w.get("idle_minutes", 30) * 60:
        return
    if w.get("sound"):
        a.mac.play(ROOT / w["sound"], wait=True)
    if w.get("greeting", True):
        a.say(a.cfg["assistant"]["greeting"])
    for name in w.get("open_apps", []):
        app = a.apps.resolve(name)
        if app:
            a.mac.open_app(app)
