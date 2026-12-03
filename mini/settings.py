"""Settings the web panel may change, and saving them to config.local.toml.

Only what's listed in EDITABLE can be changed, and every value is checked here (the server
is a trust boundary). Deliberately NOT editable from the panel: a command's `run` (a shell
command) and the HTTP host/token, so a panel can never be turned into "run anything".
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from .skills import SKILLS

# Mini's own switches, then one per installed skill (a skill that isn't installed has none)
CORE_FEATURES = ["apps", "goodnight", "wake", "http"]
FEATURES = list(dict.fromkeys(CORE_FEATURES + [s.FEATURE for s in SKILLS]))     # the AI and its model choice share one
PROVIDERS = [s.NAME for s in SKILLS if s.chat]         # the AI providers that are installed

# 1 to 4 plain words: an empty or odd wake phrase would make every sentence wake Mini.
WAKE_PHRASE = re.compile(r"^[a-z']{2,}( [a-z']{2,}){0,3}$")
CLOCK = re.compile(r"^$|^([01]?\d|2[0-3]):[0-5]\d$")    # "23:00", or "" = off
# What the menu bar app can register (ui/MiniMenu.swift parseShortcut): "option+m", "f5", "" = off
SHORTCUT = re.compile(r"^$|^((control|ctrl|option|opt|alt|shift|command|cmd)\+)+([a-z0-9]|space|return|tab|f\d{1,2})$"
                      r"|^f\d{1,2}$")

# key -> how to check it: a type, a tuple of allowed values, a pattern, or a nested dict.
EDITABLE = {
    "assistant": {"name": str, "owner": str, "rate": int, "tts": ("auto", *(s.NAME for s in SKILLS if s.voice)),
                  "replies": [str]},
    "wake": {"phrase": WAKE_PHRASE, "pause_in_calls": bool, "min_confidence": (0.75, 0.9, 0.97)},
    "listen": {"device": str, "more_seconds": int, "answer_seconds": int, "free_speech": ("vosk", "apple"),
               "cut_in": bool, "push_to_talk": SHORTCUT},
    "clap": {"double": str, "triple": str, "threshold": (0.2, 0.3, 0.45)},
    "quiet": {"from": CLOCK, "to": CLOCK},
    "features": {f: bool for f in FEATURES},
    "ai": {"providers": [PROVIDERS],
           "mode": ("fallback", "always"),
           "answer_length": ("short", "normal", "detailed")},    # + [ai.<provider>] from each provider module
}
CORE_GROUPS = set(EDITABLE)       # a module's settings in these are drawn by Mini's own cards (Voice, AI)
NAME = re.compile(r"^[a-z][a-z0-9 ]{0,29}$")       # a mode name you can say: "work", "late night"


def kind(rule) -> str | list:
    """How the panel draws a skill's setting (GET /modules): a list = a choice of these."""
    if isinstance(rule, tuple):
        return list(rule)
    return "lines" if rule == [str] else "switch" if rule is bool else "number" if rule is int else "text"


def _text(v, field: str, max_len: int = 200) -> str:
    if not isinstance(v, str) or len(v) > max_len or any(c in v for c in "\n\r\0"):
        raise ValueError(f"{field}: must be one line of text (max {max_len} characters)")
    return v.strip()


def check(changes: dict, rules: dict = EDITABLE, where: str = "") -> dict:
    """Validated copy of `changes`. Raises ValueError (with a message for the panel) if not allowed."""
    if not isinstance(changes, dict):
        raise ValueError(f"{where or 'settings'}: expected a group of settings")
    out = {}
    for key, value in changes.items():
        field = f"{where}{key}"
        rule = rules.get(key)
        if rule is None:
            raise ValueError(f"{field}: can't be changed from the panel")
        if isinstance(rule, dict):
            out[key] = check(value, rule, f"{field}.")
        elif isinstance(rule, tuple):
            if value not in rule or isinstance(value, bool):
                raise ValueError(f"{field}: must be one of {', '.join(map(str, rule))}")
            out[key] = value
        elif isinstance(rule, re.Pattern):
            if not isinstance(value, str) or not rule.match(value.strip().lower()):
                raise ValueError(f"{field}: {value!r} isn't valid here")
            out[key] = value.strip().lower()
        elif rule == [str]:                          # a list of lines, e.g. replies
            if not isinstance(value, list) or not 1 <= len(value) <= 30:
                raise ValueError(f"{field}: must be 1 to 30 lines")
            out[key] = [_text(v, field, 80) for v in value if _text(v, field, 80)]
        elif isinstance(rule, list):                 # a list of allowed words, e.g. providers
            if not isinstance(value, list) or any(v not in rule[0] for v in value) or len(set(value)) != len(value):
                raise ValueError(f"{field}: must be a list of {', '.join(rule[0])}")
            out[key] = value
        elif rule is bool:
            if not isinstance(value, bool):
                raise ValueError(f"{field}: must be on or off")
            out[key] = value
        elif rule is int:
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 400:
                raise ValueError(f"{field}: must be a number from 0 to 400")
            out[key] = value
        else:
            out[key] = _text(value, field)
    return out


def check_commands(commands: dict, current: dict, is_app=lambda name: True, is_shortcut=lambda name: False) -> dict:
    """The full set of modes from the panel. A mode's existing `run` is kept (it can't be set here).
    An app that isn't installed is kept, never refused: the panel badges it and the mode skips it, so
    one missing app (Docker) can't block saving or removing anything. Only a newly added shortcut is checked."""
    if not isinstance(commands, dict) or len(commands) > 40:
        raise ValueError("modes: expected up to 40 modes")
    out = {}
    for name, c in commands.items():
        if not isinstance(name, str) or not NAME.match(name):
            raise ValueError(f"mode {name!r}: use lowercase letters, numbers and spaces (max 30)")
        if not isinstance(c, dict) or set(c) - {"say", "open", "phrases", "shortcuts", "screens"}:
            raise ValueError(f"mode {name}: only say, open, shortcuts, screens and phrases can be set here")
        mode = {"say": _text(c.get("say", ""), f"{name}.say")}
        for key in ("open", "phrases", "shortcuts"):
            items = c.get(key, [])
            if not isinstance(items, list) or len(items) > 20:
                raise ValueError(f"mode {name}: {key} must be a list (max 20)")
            mode[key] = [_text(i, f"{name}.{key}", 80) for i in items if _text(i, f"{name}.{key}", 80)]
        had = current.get(name, {}).get("shortcuts", [])
        unknown = [s for s in mode["shortcuts"] if s not in had and not is_shortcut(s)]
        if unknown:
            raise ValueError(f"mode {name}: there's no shortcut called {unknown[0]!r}")
        if not mode["shortcuts"]:
            del mode["shortcuts"]
        screens = c.get("screens", {})            # {"Spotify": 2}: which display an app's window goes to
        if not isinstance(screens, dict) or any(a not in mode["open"] or type(n) is not int or not 1 <= n <= 6
                                                for a, n in screens.items()):
            raise ValueError(f"mode {name}: screens must be apps this mode opens, each on screen 1 to 6")
        if screens:
            mode["screens"] = screens
        if "run" in current.get(name, {}):
            mode["run"] = current[name]["run"]
        out[name] = mode
    return out


def merge(base: dict, extra: dict) -> None:
    """Deep-merge settings. `commands` and `corrections` are replaced whole, so a mode or fix
    deleted in the panel stays deleted."""
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict) and k not in ("commands", "corrections"):
            merge(base[k], v)
        else:
            base[k] = v


for _s in SKILLS:                                   # under its own group, or added to Mini's (kokoro_voice)
    merge(EDITABLE, _s.SETTINGS)


def save_local(path: Path, changes: dict) -> None:
    """Merge `changes` into config.local.toml (comments in that file are not kept)."""
    local = tomllib.loads(path.read_text()) if path.exists() else {}
    merge(local, changes)
    text = "# Your own settings (also edited by the web panel). They override config.toml.\n"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text + dumps(local))
    tmp.replace(path)


def dumps(data: dict, prefix: str = "") -> str:
    """A small TOML writer for what settings hold: text, numbers, on/off, lists and tables."""
    plain = {k: v for k, v in data.items() if not isinstance(v, dict)}
    tables = {k: v for k, v in data.items() if isinstance(v, dict)}
    out = "".join(f"{_key(k)} = {_value(v)}\n" for k, v in plain.items())
    for k, v in tables.items():
        name = f"{prefix}{_key(k)}"
        inner = dumps(v, f"{name}.")
        if any(not isinstance(x, dict) for x in v.values()) or not v:
            out += f"\n[{name}]\n"
        out += inner
    return out


def _key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _value(k)


def _value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    # TOML basic string: escape backslash, quote and every control character (a pasted tab would
    # otherwise make config.local.toml unreadable, and Mini wouldn't start).
    out = str(v).replace("\\", "\\\\").replace('"', '\\"')
    out = "".join(f"\\u{ord(c):04x}" if ord(c) < 32 or ord(c) == 127 else c for c in out)
    return '"' + out + '"'
