"""Your Apple Shortcuts by name: "run shortcut add artwork", "run add artwork", or just "add artwork".
The list of names is Mini's own (a.shortcuts): modes run shortcuts too."""
from __future__ import annotations

import re

from ... import menus
from ...commands import Intent, normalize

FEATURE = "shortcuts"
ORDER = 39                      # before menus: your own shortcut names beat a fuzzy menu item
HELP = ("Shortcuts", "Run your Apple Shortcuts by name", "run your Apple Shortcuts", ["run shortcut add artwork"])
STARTS = ["run shortcut", "run the shortcut", "shortcut"]
PHRASES = [f"{s} [unk]" for s in STARTS]
AI = "run shortcut <name>"
ACTIONS = ["shortcut"]
FREE_TEXT = {"shortcut"}


def parse(t: str, guard: bool = True) -> Intent | None:
    if m := re.match(r"^(?:run )?(?:the )?shortcut\s+(.+)$", t):
        return Intent("shortcut", m.group(1))
    return None


def find(a, name: str) -> str | None:
    return menus.find_shortcut(name, a.shortcuts)


def run(a, name: str) -> None:
    """A shortcut can do anything (send a message…), so one the AI picked asks "yes?" first."""
    found = find(a, name)
    if not found:
        return a.say(f"I can't find a shortcut called {name}.")
    if a.from_ai:
        return a.ask_yes(lambda: a.mac.run_shortcut(found), f"Run your shortcut {found}?")
    a.say(f"Running {found}.")
    a.mac.run_shortcut(found)


def handle(a, intent: Intent) -> None:
    run(a, intent.target)


def fallback(a, intent: Intent, text: str, app: str) -> bool:
    """"run add artwork": a shortcut wins over an app; "add artwork": its name, when it's no app."""
    if (intent.action == "open" and text.lower().startswith("run ") or not app and intent.fallback) \
            and find(a, intent.target):
        run(a, intent.target)
        return True
    return False


def ai_ok(command: str, a) -> bool:
    return find(a, parse(normalize(command)).target) is not None


def grammar(a) -> list[str]:
    return [f"{s} {normalize(n)}" for n in a.shortcuts for s in ("run", "shortcut", "run shortcut")]


def prompt(a, text: str) -> str:
    if text is None or not a.shortcuts:        # a conversation turn: no app context (tokens)
        return ""
    return f"\nShortcuts (command: run shortcut <name>): {', '.join(a.shortcuts)}."
