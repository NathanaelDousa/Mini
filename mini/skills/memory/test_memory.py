"""The memory skill."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403
from mini.skills import memory
memory.PATH = Path(tempfile.mkdtemp()) / "memory.json"      # never the real memory.json
mem = Assistant(load_config(), dry_run=True)
said = []
mem.mac.say = lambda text: said.append(text if isinstance(text, str) else " ".join(text))
check("memory: parse", [(i.action, i.target) for i in map(lambda t: parse(t, mem.phrases),
      ["remember that i'm vegetarian", "remember my girlfriend is called sara", "what do you know about me",
       "forget that i'm vegetarian", "forget everything about me"])],
      [("remember", "i m vegetarian"), ("remember", "my girlfriend is called sara"), ("recall", ""),
       ("forget", "i m vegetarian"), ("forget", "*")])
mem.handle("remember that i'm vegetarian")
mem.handle("remember my girlfriend is called sara")
check("memory: said back as 'you'", said[-1], "Got it. I'll remember that your girlfriend is called sara.")
mem.handle("what do you know about me")
check("memory: recall", said[-1], "You told me: you're vegetarian. your girlfriend is called sara.")
check("memory: in the AI prompt", ('"i m vegetarian"' in aimod.ai_prompt(mem, "x"), '"i m vegetarian"' in aimod.talk_prompt(mem)), (True, True))
mem.handle("forget that i am vegetarian")
check("memory: forget the closest one", [f["fact"] for f in memory.facts()], ["my girlfriend is called sara"])
mem.handle("forget everything about me")
mem.handle("yes")
check("memory: forget everything after yes", memory.facts(), [])
check("memory: panel add + forget", (memory.change(mem, {"add": "I like short answers"}),
      memory.change(mem, {"forget": "I like short answers"})), (["I like short answers"], []))

finish()
