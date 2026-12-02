"""Turns a transcribed sentence into an intent. Plain rules, no AI needed."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

from rapidfuzz import fuzz, process

FILLER = r"^(hey |ok |okay )?(mini |computer )?(please |can you |could you |would you )*"

OPEN_WORDS = ["open", "launch", "start", "run", "fire up", "boot", "load"]
CLOSE_WORDS = ["close", "quit", "exit", "kill", "shut down", "stop"]

# Whole sentences the speech recognizer may hear (its grammar); the skills (mini/skills/) add theirs. Whole phrases are far more
# accurate than a loose word list, which glued words into nonsense like "my timers is it".
FIXED_PHRASES = """
go to sleep|screen off|lock|lock the screen|lock screen
goodnight|good night|night mode|close everything|shut everything down|shut down|shutdown
never mind|cancel|nothing|hello|hi|thanks|thank you
undo that|undo the last thing|undo what you did|take that back
open it|close it|quit it|close that|open it again|close this app|open that
what can you do|what can i say|help|what are your commands
let's talk|let's chat|talk to me|conversation mode|that's all|that's it|bye|goodbye|stop talking
yes|yes please|yeah|yeah please|yep|sure|go ahead|confirm|do it|no|no thanks
and|then|and then|also
save|save as|undo|redo|copy|paste|cut|select all|find|print|duplicate|new tab|close tab|new window|close window|new folder|zoom in|zoom out|enter full screen|minimize|reload page|show all tabs|bold|italic|underline
what are my reminders|list my reminders|my reminders|show my reminders
clear my reminders|clear my timers|cancel my reminders|cancel the timer|stop the timer
how is the traffic to work|traffic to work|how long to work|how long to get to work|how long does it take to get to work
how long to get home|how long does it take to get home|how is the traffic home|how long is the drive home
""".replace("\n", "|").strip("|").split("|")
# Starts of commands whose rest can be any words: the grammar hears the start, then the
# audio is re-read without a grammar (see FREE_TEXT in main.py).
FREE_STARTS = ["remind me", "set a timer", "set a timer for", "set a reminder", "timer for",
               "start a timer", "start a timer for", "ask", "ask you", "question"]
PROJECT_STARTS = ["new project", "create a new project", "make a new project", "new project called"]
NEAR_STARTS = ["where is the nearest", "nearest", "find the nearest", "closest", "where is the closest"]
# "click export media", "run add artwork": the rest is a menu item or shortcut name.
MENU_STARTS = ["click", "click on", "choose", "menu"]
SHORTCUT_STARTS = ["run shortcut", "run the shortcut", "shortcut"]
# Said on their own, these click the menu item of the same name in the app in front.
MENU_WORDS = {"save", "save as", "undo", "redo", "copy", "paste", "cut", "select all", "find", "print", "duplicate",
              "new tab", "close tab", "new window", "close window", "new folder", "zoom in", "zoom out",
              "enter full screen", "minimize", "reload page", "show all tabs", "bold", "italic", "underline"}


# Ways to say "switch to a mode": "let's go into chill mode", "switch to work mode".
MODE_STARTS = ["start", "go to", "go into", "let's go to", "let's go into", "switch to", "switch into",
               "turn on", "activate", "enable", "time for"]
MODE_PREFIX = re.compile(r"^(let s |lets )?(go (in)?to|switch (in)?to|turn on|activate|enable|start|time for) (the )?")


def grammar_phrases(app_names: list[str], custom: list[str], reminders: bool = True,
                    projects: bool = True, extra: list[str] = ()) -> list[str]:
    """Every sentence the grammar allows: fixed commands, open/close per app, your commands."""
    out = list(FIXED_PHRASES) + list(custom) + list(extra)
    for name in app_names:
        out += [name, f"open {name}", f"open the {name}", f"launch {name}", f"start {name}",
                f"close {name}", f"quit {name}", f"and {name}"]      # "close photoshop and spotify"
    out += [f"{s} {c}" for s in MODE_STARTS for c in custom]
    starts = ((FREE_STARTS if reminders else []) + (PROJECT_STARTS if projects else []) + NEAR_STARTS
              + MENU_STARTS + SHORTCUT_STARTS)
    out += [f"{s} [unk]" for s in starts]
    return out


# Commands whose words after the start can be anything (the grammar hears those as [unk]).
OPEN_ENDED = tuple(FREE_STARTS + PROJECT_STARTS + NEAR_STARTS + MENU_STARTS + SHORTCUT_STARTS)


def snap(heard: str, phrases: list[str], cutoff: float = 75) -> str:
    """The recognizer can blend sentences ("open photo start"); pick the closest allowed one.
    Free-text commands (reminders, projects) are left alone: their words aren't in the grammar."""
    if not heard or not phrases or heard.startswith(OPEN_ENDED):
        return heard
    best = process.extractOne(heard, phrases, scorer=fuzz.ratio, score_cutoff=cutoff)
    return best[0] if best else heard


# What Mini can do, per [features] switch: (label, its switch in the panel, what it does in a
# few spoken words, examples you can say). For "what can you do?", the panel's Commands page and
# its feature switches. The skills add theirs.
HELP = {
    "apps": ("Apps", "Open and close apps by name", "open and close apps",
             ["open photoshop", "close spotify", "close photoshop and spotify"]),
    "screen": ("Screen", "Sleep and lock", "sleep or lock the screen", ["go to sleep", "lock the screen"]),
    "reminders": ("Reminders", "Reminders and timers", "set reminders and timers",
                  ["remind me in ten minutes to check the export", "set a timer for five minutes", "what are my reminders"]),
    "goodnight": ("Goodnight", "Closes apps, mutes, screen off", "shut everything down for the night", ["goodnight", "shut down"]),
    "maps": ("Traffic & places", "Apple Maps: travel times, nearest shops", "check traffic",
             ["how long to get home", "where is the nearest supermarket"]),
    "projects": ("Projects", "“New project …” folders", "make project folders", ["new project retro mac"]),
    "menus": ("App menus", "“Save”, “export media”: menus of the app in front", "click app menus",
              ["save", "click export media", "zoom in"]),
    "shortcuts": ("Shortcuts", "Run your Apple Shortcuts by name", "run your Apple Shortcuts", ["run shortcut add artwork"]),
    "ai": ("AI", "Questions and conversation", "answer questions and talk",
           ["ask how many frames is three seconds", "let's talk"]),
}


@dataclass
class Intent:
    action: str          # open | close | custom | volume | time | sleep | lock | hello | cancel | unknown | ...
    target: str = ""
    fallback: bool = False   # nothing matched; the text was only guessed to be an app name


def normalize(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s]", " ", t)
    t = " ".join(t.split())
    t = re.sub(FILLER, "", t).strip()
    return re.sub(r"\s*\b(please|for me|now)$", "", t).strip()


# Near-misses: "turn the music off", "is it going to rain". A sentence counts as a command if every
# word in it is one that command's own phrases use (FIXED_PHRASES, plus the skills' WORDS), or a filler
# word, and there are two or more of them. Questions have words no command knows ("what's the
# latest deepseek model"), so they never match; closer guessing is the AI's job.
FILLER_WORDS = set("the a an it is are my me please right now this that just to of for on in be "
                   "going gonna will do does i you can could hey mini".split())
# Never guessed: these act on everything (goodnight) or only make sense said exactly.
NOT_GUESSED = {"goodnight", "cancel", "yes", "talk", "hello", "help", "undo", "menu", "open", "unknown"}


@cache
def _vocab() -> dict[tuple, set[str]]:
    out: dict[tuple, set[str]] = {}
    for p in FIXED_PHRASES:
        i = _parse(p, {}, guard=False)
        if i.action not in NOT_GUESSED:
            key = (i.action, i.target) if i.target else (i.action,)
            out.setdefault(key, set()).update(normalize(p).split())
    for key, words in ((k, w) for s in SKILLS for k, w in s.WORDS.items()):
        out[key] |= set(words.split())
    return out


def closest(t: str) -> Intent | None:
    """The one command whose words explain all of `t` (normalized), or None."""
    words = set(t.split()) - FILLER_WORDS
    if len(words) < 2:                        # one word ("music") is an app name or a menu item
        return None
    fits = [key for key, vocab in _vocab().items() if words <= vocab]
    return Intent(*fits[0]) if len(fits) == 1 else None


def parse(text: str, custom: dict[str, str] | None = None) -> Intent:
    """`custom` maps normalized phrases to the user's [commands] names; those win over built-ins."""
    intent = _parse(text, custom or {})
    return (intent.fallback and closest(intent.target)) or intent


def only_words_of(t: str, key: tuple) -> bool:
    """Weather and time are caught by one word ("rain", "time"), so check there's nothing more:
    "what's the difference between rain and snow" is a question, not a forecast."""
    return set(t.split()) <= _vocab()[key] | FILLER_WORDS


def _parse(text: str, custom: dict[str, str], guard: bool = True) -> Intent:
    t = normalize(text)
    if not t:
        return Intent("unknown")
    if t in custom:
        return Intent("custom", custom[t])
    if MODE_PREFIX.sub("", t) in custom:
        return Intent("custom", custom[MODE_PREFIX.sub("", t)])
    m = re.match(r"^(ask|question)( you)?\b\s*(.*)$", t)
    if m:
        return Intent("ask", m.group(3))

    if m := re.fullmatch(r"(open|close|quit|launch|start)( it| that| this)( app| again)?", t):
        return Intent("close" if m.group(1) in ("close", "quit") else "open", "it")   # main.py: the last app
    if t in {"yes", "yes please", "yeah", "yeah please", "yep", "sure", "go ahead", "confirm", "do it"}:
        return Intent("yes")
    if t in {"let s talk", "let s chat", "lets talk", "lets chat", "talk to me", "conversation mode"}:
        return Intent("talk")              # a conversation with the AI (main.py)
    if t in {"nevermind", "never mind", "cancel", "nothing", "no", "no thanks",
             "that s all", "that s it", "bye", "goodbye", "stop talking"}:
        return Intent("cancel")
    if t in {"goodnight", "good night", "night mode", "close everything", "shut everything down",
             "shut it all down", "goodnight mode", "good night mode", "shut down", "shutdown"}:
        return Intent("goodnight")

    # Reminders and timers
    if re.search(r"\b(clear|cancel|delete|remove|stop)\b.*\b(reminders?|timers?)\b", t):
        return Intent("reminders_clear")
    if re.search(r"\b(what|list|show|read)\b.*\breminders?\b|\bmy reminders\b", t):
        return Intent("reminders_list")
    if re.match(r"^(remind me|set (a )?(timer|reminder)|(start )?(a )?timer)\b", t):
        return Intent("remind", t)
    if t in {"hello", "hi", "thanks", "thank you"}:
        return Intent("hello", t)
    if t in {"what can you do", "what can i say", "help", "what are your commands", "what do you do"}:
        return Intent("help")
    if t in {"undo that", "undo the last thing", "undo what you did", "take that back", "undo it"}:
        return Intent("undo")              # plain "undo" stays the menu item of the app in front

    # Apple Maps: "how's the traffic to work", "how long to get home", "nearest supermarket"
    # Only your saved places ([places] home/work): "how long to boil an egg" is a question for the AI.
    m = (re.search(r"\b(?:traffic|how long|how far|drive|commute)\b.*?\bto (?:get |go |drive )?(?:to )?(?:the |my )?(home|work)$", t)
         or re.search(r"\b(?:traffic|drive|commute|how long)\b.*?\b(home|work)$", t))
    if m:
        return Intent("traffic", m.group(1))
    # Not "the nearest star to earth": a place relative to something else is a question for the AI.
    m = (re.search(r"\b(?:nearest|closest)\s+((?:(?! to | from | in the ).)+)$", t)
         or re.search(r"^(?:find|where s|where is|is there)?\s*(?:a |an |the )?(.+?)\s+(?:nearby|near me|near here|close by|around here)$", t))
    if m:
        return Intent("near", m.group(1))
    # The name may be missing here: the speech grammar can't hear free words, so the
    # audio gets re-read without it (see FREE_TEXT in main.py).
    m = re.match(r"^(new|(create|make|start)( a)?( new)?) project\b( called| named)?\s*(.*)$", t)
    if m:
        return Intent("project", m.group(6))

    # In-app control: menu items of the app in front, and Apple Shortcuts
    if t in MENU_WORDS:
        return Intent("menu", t)
    m = re.match(r"^(?:click(?: on)?|choose|menu)\s+(?:the )?(.+)$", t)
    if m:
        return Intent("menu", m.group(1))
    m = re.match(r"^(?:run )?(?:the )?shortcut\s+(.+)$", t)
    if m:
        return Intent("shortcut", m.group(1))

    for skill in SKILLS:                             # weather, music, volume… (mini/skills/)
        if intent := skill.parse(t, guard):
            return intent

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

    # Whole sentences only: "what is a lock screen" is a question, not a reason to lock the Mac.
    if re.fullmatch(r"(go to sleep|sleep|screen off|turn (off the screen|the screen off)|put the (screen|mac) to sleep)( now)?", t):
        return Intent("sleep")
    if re.fullmatch(r"lock( the| my)?( screen| mac| computer)?( now)?", t):
        return Intent("lock")

    # Just saying an app name ("premiere pro") also opens it
    return Intent("open", t, fallback=True)


# Every file in mini/skills/ is a skill, tried in name order. They import Intent and only_words_of
# from here, so they're loaded last.
import importlib  # noqa: E402
import pkgutil  # noqa: E402
from pathlib import Path  # noqa: E402

# What a skill may leave out (see mini/skills/__init__.py): these stand in for it.
OPTIONAL = {"STARTS": [], "WORDS": {}, "FREE_TEXT": set(), "LOCAL_ONLY": set(), "SETTINGS": {},
            "installed": lambda: True, "tick": None, "prompt": None, "status": None, "health": None}
SKILLS = [importlib.import_module(f"{__package__}.skills.{m.name}")
          for m in sorted(pkgutil.iter_modules([str(Path(__file__).with_name("skills"))]), key=lambda m: m.name)]
for _s in SKILLS:
    for _k, _v in OPTIONAL.items():
        vars(_s).setdefault(_k, _v)
SKILLS = [s for s in SKILLS if s.installed()]      # its model or package is missing: as if it weren't there
FIXED_PHRASES += [p for s in SKILLS for p in s.PHRASES]
OPEN_ENDED += tuple(start for s in SKILLS for start in s.STARTS)
HELP.update({s.FEATURE: s.HELP for s in SKILLS})
