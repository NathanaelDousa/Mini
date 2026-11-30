"""Turns a transcribed sentence into an intent. Plain rules, no AI needed."""
from __future__ import annotations

import re
from dataclasses import dataclass

FILLER = r"^(hey |ok |okay )?(mini |computer )?(please |can you |could you |would you )*"

OPEN_WORDS = ["open", "launch", "start", "run", "fire up", "boot", "load"]
CLOSE_WORDS = ["close", "quit", "exit", "kill", "shut down", "stop"]

# Words the speech recognizer should listen for (used to build the grammar)
COMMAND_VOCAB = set(
    " ".join(OPEN_WORDS + CLOSE_WORDS).split()
    + "hey mini computer please can you could would mode volume up down louder quieter "
      "mute unmute what time is it sleep go to the screen lock nevermind never mind cancel "
      "hello hi thanks thank goodnight good night everything all turn it off shut nothing ok okay "
      "the app for me now show read remove".split()
)


@dataclass
class Intent:
    action: str          # open | close | custom | volume | time | sleep | lock | hello | cancel | unknown | ...
    target: str = ""


def normalize(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s]", " ", t)
    t = " ".join(t.split())
    t = re.sub(FILLER, "", t).strip()
    return re.sub(r"\s*(please|for me|now)$", "", t).strip()


def parse(text: str, custom: dict[str, str] | None = None) -> Intent:
    """`custom` maps normalized phrases to the user's [commands] names; those win over built-ins."""
    t = normalize(text)
    custom = custom or {}
    if not t:
        return Intent("unknown")
    if t in custom:
        return Intent("custom", custom[t])

    if t in {"nevermind", "never mind", "cancel", "nothing"}:
        return Intent("cancel")
    if t in {"goodnight", "good night", "night mode", "close everything", "shut everything down",
             "shut it all down", "goodnight mode", "good night mode"}:
        return Intent("goodnight")

    # Reminders and timers
    if re.search(r"\b(clear|cancel|delete|remove)\b.*\b(reminders?|timers?)\b", t):
        return Intent("reminders_clear")
    if re.search(r"\b(what|list|show|read)\b.*\breminders?\b|\bmy reminders\b", t):
        return Intent("reminders_list")
    if re.match(r"^(remind me|set (a )?(timer|reminder)|(start )?(a )?timer)\b", t):
        return Intent("remind", t)
    if t in {"hello", "hi", "thanks", "thank you"}:
        return Intent("hello", t)

    for w in sorted(OPEN_WORDS, key=len, reverse=True):
        if t.startswith(w + " "):
            target = t[len(w) + 1:]
            target = re.sub(r"^(up |the |app )+", "", target).removesuffix(" app")
            if target in custom:                     # "start work mode"
                return Intent("custom", custom[target])
            return Intent("open", target)
    for w in sorted(CLOSE_WORDS, key=len, reverse=True):
        if t.startswith(w + " "):
            target = re.sub(r"^(the |app )+", "", t[len(w) + 1:]).removesuffix(" app")
            return Intent("close", target)

    if t in {"mute", "unmute"}:
        return Intent("volume", t)
    if re.search(r"\b(volume up|louder|turn it up)\b", t):
        return Intent("volume", "up")
    if re.search(r"\b(volume down|quieter|turn it down)\b", t):
        return Intent("volume", "down")
    if re.search(r"\btime\b", t):
        return Intent("time")
    if re.search(r"\b(go to sleep|sleep|screen off)\b", t):
        return Intent("sleep")
    if re.search(r"\block\b", t):
        return Intent("lock")

    # Just saying an app name ("premiere pro") also opens it
    return Intent("open", t)
