"""The install-time feature checklist, from each skill's module.toml. ./install.sh runs it:

  python -m mini.installer choose [--features news,maps] [--also kokoro] [--without piper]
                                                           ask for each feature (or take the list),
                                                           save the choice to [features] in config.local.toml
  python -m mini.installer plan                            what the features that are on need, one per line:
                                                           "pip <package>" and "get <sha256> <to> <url> <label>"
"""
from __future__ import annotations

import sys

from . import commands, settings
from .main import load_config
from .paths import DATA


def modules() -> dict[str, object]:
    """{folder name: module} for every module with a switch of its own, installed or not (the call pause is
    part of the wake word). A voice or AI provider with nothing to install isn't listed: it's picked in Settings."""
    names = {s.NAME for s in commands.ALL}
    return {s.NAME: s for s in commands.ALL if s.MODULE and s.FEATURE not in settings.CORE_FEATURES
            and not (s.FEATURE != s.NAME and s.FEATURE in names)        # part of another's switch (aimodel: ai)
            and (s.MODULE.get("pip") or s.MODULE.get("models") or not (s.voice or s.chat))}


def line(name: str, s) -> str:
    """One checklist line: label, what it does, and what it costs you."""
    m = s.MODULE
    extra = (["uses the internet"] if m.get("online") else []) + [f"needs {p}" for p in m.get("permissions", [])] \
        + [f"needs {n}" for n in m.get("needs", [])] + [f"downloads {d.get('size', '')}".strip() for d in m.get("models", [])]
    return f"{m['label']}: {m['about']}" + (f" ({', '.join(extra)})" if extra else "")


def choose(names: list[str] | None, also=(), without=()) -> dict[str, bool]:
    """Which features are on: `names` as given (--features), else asked one by one. `also`/`without`:
    on or off whatever else is chosen (./install.sh --kokoro, --no-piper). Saved to config.local.toml."""
    mods, features = modules(), load_config().get("features", {})
    unknown = (set(names or []) | set(also) | set(without)) - set(mods)
    if unknown:
        sys.exit(f"Unknown feature: {', '.join(sorted(unknown))}. Choose from: {', '.join(mods)}")
    was = {n: features.get(s.FEATURE, s.MODULE.get("default", True)) for n, s in mods.items()}
    was |= {n: True for n in also} | {n: False for n in without}
    if names is not None:                        # a voice or AI not named stays as it was (Piper stays on)
        on = {n: n in names or (was[n] and bool(s.voice or s.chat)) for n, s in mods.items()}
    elif not sys.stdin.isatty():                 # a script: keep what's set
        if not (also or without):
            return {}
        on = was
    else:
        print("Which features do you want? Press Enter to keep the answer in brackets.")
        on = {}
        for n, s in mods.items():
            answer = input(f"  {line(n, s)} [{'Y/n' if was[n] else 'y/N'}] ").strip().lower()
            on[n] = answer.startswith("y") if answer else was[n]
    for n, s in mods.items():                    # weather without maps can't find your home
        missing = [d for d in s.MODULE.get("needs", []) if not on.get(d, True)]
        if on[n] and missing:
            print(f"  {s.MODULE['label']} is off too: it needs {', '.join(missing)}.")
            on[n] = False
    chosen = {mods[n].FEATURE: v for n, v in on.items()}
    settings.save_local(DATA / "config.local.toml", {"features": chosen})
    print("Features on: " + (", ".join(n for n, v in on.items() if v) or "none"))
    return chosen


def plan() -> list[str]:
    """What the features that are on need installed: pip packages and downloads (each one asked about first)."""
    features = load_config().get("features", {})
    out = []
    for s in modules().values():
        if features.get(s.FEATURE, s.MODULE.get("default", True)):
            out += [f"pip {p}" for p in s.MODULE.get("pip", [])]
            out += [f"get {d['sha256']} {d['to']} {d['url']} {s.MODULE['label']} {d.get('size', '')}".rstrip()
                    for d in s.MODULE.get("models", [])]
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["choose"]:
        flag = lambda name: next((a.split("=", 1)[1] for a in args if a.startswith(f"--{name}=")), None)
        names = lambda given: [n.strip() for n in (given or "").split(",") if n.strip()]
        choose(names(flag("features")) if flag("features") is not None else None, names(flag("also")), names(flag("without")))
    elif args[:1] == ["plan"]:
        print("\n".join(plan()))
    else:
        sys.exit(__doc__)
