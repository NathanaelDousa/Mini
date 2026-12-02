"""Menus of the app in front: "save", "click export media", or just "export media". Risky items
(delete, quit, send…) ask "yes?" first, unless you said their exact name. A submenu's name
("export") lists its items and listens for which one. Needs Accessibility (mini/menus.py)."""
from __future__ import annotations

import re
import time

from ... import menus
from ...commands import Intent, normalize

FEATURE = "menus"
ORDER = 40                      # before the other skills, as Mini's own rules were
HELP = ("App menus", "“Save”, “export media”: menus of the app in front", "click app menus",
        ["save", "click export media", "zoom in"])
STARTS = ["click", "click on", "choose", "menu"]
# Said on their own, these click the menu item of the same name in the app in front.
WORDS_ALONE = ["save", "save as", "undo", "redo", "copy", "paste", "cut", "select all", "find", "print", "duplicate",
               "new tab", "close tab", "new window", "close window", "new folder", "zoom in", "zoom out",
               "enter full screen", "minimize", "reload page", "show all tabs", "bold", "italic", "underline"]
PHRASES = WORDS_ALONE + [f"{s} [unk]" for s in STARTS]
AI = "save, undo, new tab"
ACTIONS = ["menu"]
FREE_TEXT = {"menu"}


def parse(t: str, guard: bool = True) -> Intent | None:
    if t in WORDS_ALONE:
        return Intent("menu", t)
    if m := re.match(r"^(?:click(?: on)?|choose|menu)\s+(?:the )?(.+)$", t):
        return Intent("menu", m.group(1))
    return None


def handle(a, intent: Intent) -> None:
    if not menu(a, intent.target):
        a.say(f"I can't find {intent.target} in the menus.")


def fallback(a, intent: Intent, text: str, app: str) -> bool:
    """A menu item of the app in front: exactly its name beats a fuzzy app name; close is enough without one."""
    if intent.action != "open" or not intent.fallback or len(intent.target.split()) > 4:
        return False
    return menu(a, intent.target, quiet=True, cutoff=100) or (not app and menu(a, intent.target, quiet=True))


def menu(a, spoken: str, quiet: bool = False, cutoff: float = 80, within: list[list[str]] | None = None) -> bool:
    """Click the menu item of the app in front that `spoken` means. False if there's none."""
    try:
        app, items = menus.front_menus(ask=not quiet)
        items = within or items
    except RuntimeError as e:
        print(f"  (menus: {e})")
        if not quiet:
            a.say(str(e))
            if "Accessibility" in str(e):
                a.mac.open_path("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")
        return not quiet
    path = menus.find(spoken, items, cutoff)
    if not path:
        return False
    if path not in items:                      # a submenu
        choices = menus.inside(path, items)
        if len(choices) > 1:
            names = [c[-1].rstrip(".…") for c in choices[:6]]
            # The next sentence picks one ("media"); anything else drops the question.
            a.asking = (lambda i: i.action in ("open", "menu") and menu(a, i.target, cutoff=60, within=choices),
                        time.time())
            a.say(f"{path[-1]}: {', '.join(names)}. Which one?")
            return True
        path = choices[0]
    exact = normalize(spoken) in (normalize(path[-1]), normalize(" ".join(path)), normalize(" ".join(path[1:])))
    if menus.risky(path) and (a.from_ai or not exact):
        a.ask_yes(lambda: click(a, path), f"{menus.spoken(path)}, in {app}?")
        return True
    click(a, path)
    return True


def click(a, path: list[str]) -> None:
    print(f"  menu: {' > '.join(path)}")
    if a.mac.dry_run:
        return
    try:
        menus.click(path)
    except RuntimeError as e:
        a.say(str(e))


def ai_ok(command: str, a) -> bool:
    """Only items that really exist (risky ones still ask "yes?")."""
    try:
        return menus.find(parse(normalize(command)).target, menus.front_menus()[1], cutoff=95) is not None
    except RuntimeError:
        return False


def grammar_now(a) -> list[str]:
    """The front app's menu items as sentences the speech grammar should know right now:
    "quick export as png", "click quick export as png", and submenu names ("export")."""
    try:
        items = menus.front_menus()[1]
    except RuntimeError:
        return []
    names = {normalize(n) for path in items for n in path[1:]}
    # Also the start of long names: "quick export" for "Quick Export as PNG".
    names |= {" ".join(n.split()[:k]) for n in names for k in (2, 3) if len(n.split()) > k}
    return [s for n in names if 0 < len(n.split()) <= 5 for s in (n, f"click {n}")]


def prompt(a, text: str) -> str:
    """The app in front and its menu items that look like what was said."""
    if text is None:                           # a conversation turn: no app context (tokens)
        return ""
    from ...main import relevant               # not at load: main needs every skill loaded first
    try:
        app, items = menus.front_menus()
    except RuntimeError:
        return ""
    paths = relevant(text, [" > ".join(i) for i in items], 25)
    return f"\nThe app in front is {app}." + (
        f" Menu items that may fit (command: click <menu> > <item>): {'; '.join(paths)}." if paths else "")
