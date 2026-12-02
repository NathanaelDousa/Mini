"""Memory you control: "remember that I like short answers", "what do you know about me",
"forget that I like short answers". Facts are kept in memory.json on this Mac (not in git), shown
and editable in the panel, and sent along with AI questions so answers fit you."""
import json
import re
import threading
import time
from pathlib import Path

from rapidfuzz import fuzz, process

from ...commands import Intent

FEATURE = "memory"
HELP = ("Memory", "Remembers what you tell it about you (sent along with AI questions)",
        "remember things about you", ["remember that I like short answers", "what do you know about me",
                                      "forget that I like short answers"])
STARTS = ["remember that", "remember my", "forget that", "forget my"]   # the rest can be any words
PHRASES = [f"{s} [unk]" for s in STARTS] + [
    "what do you know about me", "what do you remember about me", "what do you remember",
    "forget everything about me", "forget everything you know about me", "forget that"]
WORDS = {}
AI = "remember that <fact about the user>, what do you know about me, forget that <fact>"
ACTIONS = ["remember", "recall", "forget"]
FREE_TEXT = {"remember", "forget"}

PATH = Path(__file__).resolve().parents[3] / "memory.json"
MAX_FACTS, MAX_CHARS = 50, 200
_lock = threading.Lock()


def facts() -> list[dict]:
    try:
        data = json.loads(PATH.read_text())
        return [f for f in data if isinstance(f, dict) and isinstance(f.get("fact"), str)]
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(items[-MAX_FACTS:], indent=1))
    tmp.replace(PATH)


def add(fact: str) -> str:
    fact = " ".join(str(fact).split())[:MAX_CHARS].rstrip(".")
    if not fact:
        raise ValueError("there's nothing to remember")
    with _lock:
        items = [f for f in facts() if f["fact"].lower() != fact.lower()]
        _save(items + [{"t": time.time(), "fact": fact}])
    return fact


def forget(what: str = "") -> str | None:
    """Forget the fact closest to `what` (the last one if empty). Returns it, or None."""
    with _lock:
        items = facts()
        if not items:
            return None
        if not what:
            i = len(items) - 1
        else:
            best = process.extractOne(what.lower(), [f["fact"].lower() for f in items], scorer=fuzz.WRatio)
            if not best or best[1] < 60:
                return None
            i = best[2]
        gone = items.pop(i)
        _save(items)
    return gone["fact"]


def remove(fact: str) -> None:
    """Forget exactly this fact (the panel's ×)."""
    with _lock:
        _save([f for f in facts() if f["fact"] != fact])


def forget_all() -> None:
    with _lock:
        _save([])


def prompt(a, text: str) -> str:
    """For the AI prompt: a few short lines, cheap on tokens."""
    items = facts()
    return ("\nThe user asked you to remember (their words): " + "; ".join(f'"{f["fact"]}"' for f in items) + "."
            if items else "")


def change(a, body: dict) -> list[str]:
    """The panel's Memory card (POST /memory): add a fact or forget one. Returns them all."""
    if not a.on("memory"):
        raise ValueError("Memory is off")
    if body.get("add"):
        add(str(body["add"]))
    elif body.get("forget"):
        remove(str(body["forget"]))
    return [f["fact"] for f in facts()]


def status(a) -> dict:
    """For the panel's Memory card."""
    return {"memory": [f["fact"] for f in facts()]}


# "my girlfriend is called sara" read back: "your girlfriend is called sara"
_YOU = {"i": "you", "me": "you", "my": "your", "mine": "yours", "myself": "yourself", "am": "are",
        "i'm": "you're", "im": "you're", "i've": "you've", "i'd": "you'd", "i'll": "you'll", "was": "were"}


def as_you(fact: str) -> str:
    fact = re.sub(r"\bi (m|ve|d|ll)\b", r"i'\1", fact)        # speech text lost its apostrophes
    words = fact.split()
    out = [_YOU.get(w.lower(), w) for w in words]
    # "was" only after "i": "it was" stays
    out = [w if not (words[i].lower() == "was" and (i == 0 or words[i - 1].lower() != "i")) else words[i]
           for i, w in enumerate(out)]
    return " ".join(out)


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.fullmatch(r"what do you (know|remember)( about me)?", t):
        return Intent("recall")
    if re.fullmatch(r"forget (everything|all)( (you know )?about me)?", t):
        return Intent("forget", "*")
    if m := re.match(r"^forget (that|my)\b\s*(.*)$", t):
        rest = m.group(2)
        return Intent("forget", f"my {rest}" if m.group(1) == "my" else rest)
    if m := re.match(r"^remember (that|my)\b\s*(.+)$", t):
        return Intent("remember", f"my {m.group(2)}" if m.group(1) == "my" else m.group(2))
    return None


def handle(a, intent: Intent) -> None:
    if intent.action == "remember":
        fact = add(intent.target)
        a.say(f"Got it. I'll remember that {as_you(fact)}.")
    elif intent.action == "recall":
        items = facts()
        a.say("You told me: " + ". ".join(as_you(f["fact"]) for f in items[-8:]) + "."
              if items else "Nothing yet. Say: remember that, and something about you.")
    elif intent.target == "*":
        if facts():
            a.ask_yes(lambda: (forget_all(), a.say("Done. I forgot everything you told me.")),
                      "Forget everything you told me?")
        else:
            a.say("There's nothing to forget.")
    elif gone := forget(intent.target):
        a.say(f"Okay, I forgot that {as_you(gone)}.")
    else:
        a.say("I don't remember that.")
