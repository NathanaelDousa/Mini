"""Control inside apps: click menu items of the app in front ("save", "export media", "new tab")
and run your Apple Shortcuts ("run add artwork").

Menus need Accessibility permission (macOS asks the first time). Shortcuts need nothing.
"""
from __future__ import annotations

import re
import subprocess
import time

from rapidfuzz import fuzz, process

from . import helpers

# Menu items that lose work or reach other people: these are only clicked after you say "yes".
RISKY = re.compile(r"\b(delete|remove|erase|quit|close|clear|empty|trash|discard|revert|log ?out|restart|"
                   r"shut ?down|send|purchase|buy|uninstall|format|replace all|sign out|reset|force)\b", re.I)

_cache: dict = {"t": 0.0}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", s.lower()).split())


def front_menus(max_age: float = 5, ask: bool = False) -> tuple[str, list[list[str]]]:
    """(app name, menu paths like ["File", "Export", "Media…"]) of the app in front.
    `ask`: let macOS show its Accessibility permission dialog if it's missing."""
    if time.time() - _cache["t"] > max_age or ask:
        reply = helpers.run("menus", "list", *(["--ask"] if ask else []), timeout=10)
        _cache.update(t=time.time(), app=reply["app"], items=reply["items"])
    return _cache["app"], _cache["items"]


def find(spoken: str, items: list[list[str]], cutoff: float = 80) -> list[str] | None:
    """The menu item someone means: "export media" -> ["File", "Export", "Media…"], "save" -> ["File", "Save"].
    The item's own name counts most; its menu path breaks ties ("file save" also works)."""
    q = _norm(spoken)
    if not q or not items:
        return None
    # The app's own menu (Photoshop > Settings > Export…) comes last: you usually mean File, Edit, …
    own = items[0][0]
    names = {}
    for path in sorted(items, key=lambda p: p[0] == own):
        leaf = _norm(path[-1])
        if leaf:
            names.setdefault(leaf, path)                          # the first menu wins (File before Edit)
            names.setdefault(_norm(" ".join(path[1:])), path)     # "export media"
            names.setdefault(_norm(" ".join(path)), path)         # "file export media"
        if len(path) > 2:                                         # a submenu's name ("export"): the
            names.setdefault(_norm(path[-2]), path[:-1])          # caller asks which item in it
    if q in names:
        return names[q]
    best = process.extractOne(q, list(names), scorer=_score, score_cutoff=cutoff)
    return names[best[0]] if best else None


def _score(q: str, name: str, **_) -> float:
    """Spelling closeness, but saying the start of a long name counts too:
    "quick export" -> "Quick Export as PNG". An exact name still scores highest."""
    score = fuzz.ratio(q, name)
    if name.startswith(q + " "):
        score = max(score, 85 + 10 * len(q) / len(name))
    return score


def click(path: list[str]) -> None:
    helpers.run("menus", "click", *path, timeout=10)
    _cache["t"] = 0.0                                              # the menus may change now


def inside(path: list[str], items: list[list[str]]) -> list[list[str]]:
    """The items of a submenu: ["File", "Export"] -> [["File", "Export", "Media…"], …]."""
    return [i for i in items if i[:len(path)] == path and len(i) > len(path)]


def risky(path: list[str]) -> bool:
    return bool(RISKY.search(path[-1]))


def spoken(path: list[str]) -> str:
    """["File", "Export", "Media…"] -> "Export, Media" (for saying it back)."""
    return ", ".join(p.rstrip(".…") for p in path[1:])


# ── Apple Shortcuts (the Shortcuts app) ──
def shortcut_names() -> list[str]:
    try:
        out = subprocess.run(["shortcuts", "list"], capture_output=True, text=True, timeout=10)
        return [n for n in out.stdout.splitlines() if n.strip()]
    except (OSError, subprocess.TimeoutExpired):                   # not a Mac
        return []


def find_shortcut(spoken_name: str, names: list[str], cutoff: float = 80) -> str | None:
    by_norm = {_norm(n): n for n in names}
    best = process.extractOne(_norm(spoken_name), list(by_norm), scorer=fuzz.ratio, score_cutoff=cutoff)
    return by_norm[best[0]] if best else None
