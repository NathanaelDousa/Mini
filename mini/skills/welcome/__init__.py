"""Welcome: when a clap wakes the Mac after a while away, a sound, the greeting and your apps ([welcome])."""
import random
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]

FEATURE = "welcome"


def woken(a) -> bool:
    """True: Mini asked how you are and wants to hear the answer (main listens, no wake word)."""
    w = a.cfg.get("welcome", {})
    if time.time() - a.last_active <= w.get("idle_minutes", 30) * 60:
        return False
    if w.get("sound"):
        a.mac.play(ROOT / w["sound"], wait=True)
    from .. import BY_ACTION                  # at use: the skills are still loading at import
    asked = False
    if w.get("greeting", True):
        owner = a.cfg["assistant"].get("owner") or "sir"
        lines = a.cfg["assistant"].get("greeting") or ["Welcome back, {owner}."]
        line = random.choice([lines] if isinstance(lines, str) else lines).replace("{owner}", owner)
        asked = line.endswith("?") and "ask" in BY_ACTION and a.on("ai") and bool(a.cfg.get("ai", {}).get("providers"))
        if not asked and line.endswith("?"):
            line = f"Welcome back, {owner}."      # no AI to answer: no question
        a.say(line)
        if asked:   # the answer goes to the AI as a conversation that already holds the question
            a.talk = {"history": [{"role": "user", "content": "(I just got back to my Mac.)"},
                                  {"role": "assistant", "content": line}], "summary": "", "last": time.time()}
    for name in w.get("open_apps", []):
        app = a.apps.resolve(name)
        if app:
            a.mac.open_app(app)
    return asked
