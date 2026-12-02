"""Picking the AI and its model by voice (nothing saved to the real config, no network)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

from mini import ai
from mini.commands import parse

for text, want in [("hey mini use deep seek pro", "deep seek pro"), ("switch to the faster model", "faster"),
                   ("use a smarter model", "smarter"), ("which ai are you using", "which"), ("use ollama", "ollama"),
                   ("switch to claude haiku", "claude haiku"), ("use the timer", None), ("use it", None)]:
    got = parse(text)
    check(f"parse {text!r}", got.target if got.action == "ai_model" else None, want)

said, saved = [], []
m = Assistant(load_config(), dry_run=True)
m.say = said.append
m.cfg.setdefault("features", {})["ai"] = True       # the AI choice is part of the AI's switch
real = settings.save_local, ai.ready
settings.save_local = lambda path, changes: saved.append(changes)       # never the real config.local.toml
ai.ready = lambda p: p == "deepseek"
m.cfg["ai"] |= {"providers": ["ollama", "deepseek"], "deepseek": {"model": "deepseek-flash"}}
do = m.handle
do("which ai are you using")
check("which: the first one that can answer", said[-1], "DeepSeek, deepseek flash.")
do("use deep seek pro")
check("use deepseek pro: first in line, that model, saved", (said[-1], m.cfg["ai"]["providers"], saved[-1]),
      ("Now using DeepSeek, deepseek v4 pro.", ["deepseek", "ollama"],
       {"ai": {"providers": ["deepseek", "ollama"], "deepseek": {"model": "deepseek-v4-pro"}}}))
do("switch to the faster model")
check("faster: the next quicker one it knows", m.cfg["ai"]["deepseek"]["model"], "deepseek-flash")
do("switch to the faster model")
check("faster: already the fastest", said[-1], "That's already the fastest DeepSeek model I know.")
do("use llama")
check("a provider without its model: keeps the model, says it can't answer yet",
      (m.cfg["ai"]["providers"][0], said[-1]), ("ollama", "Now using Ollama, llama3.2:3b. It isn't running right now."))
if "claude" not in ai.providers():
    do("use claude")
    check("not installed: says how to add it", said[-1], "Claude isn't installed. Add it with ./install.sh --claude.")
settings.save_local, ai.ready = real
finish()
