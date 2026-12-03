"""Coming back: the clap greeting asks how you are (with the AI) and the answer goes to the AI."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

from mini.skills import welcome

said = []
m = Assistant(load_config(), dry_run=True)
m.say = said.append
m.cfg["assistant"]["owner"] = "Nat"
m.cfg.setdefault("features", {})["ai"] = True
m.cfg.setdefault("ai", {})["providers"] = ["deepseek"]
m.last_active = 0                                   # away for ages

check("welcome: with the AI it asks how you are, and wants the answer", welcome.woken(m), True)
check("welcome: the question has your name", ("Nat" in said[-1], said[-1].endswith("?")), (True, True))
check("welcome: the answer goes to the AI with the question in the conversation",
      [r["role"] for r in m.talk["history"]], ["user", "assistant"])

m.talk = None
m.cfg["ai"]["providers"] = []
check("welcome: without the AI no question is asked", (welcome.woken(m), said[-1], m.talk), (False, "Welcome back, Nat.", None))

m.last_active = time.time()
check("welcome: not after a short break", welcome.woken(m), False)
finish()
