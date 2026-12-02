"""Which AI answers, by voice: "use deepseek pro", "switch to claude", "switch to the faster model",
"which AI are you using". Part of the AI's switch; the providers are modules of their own."""
from __future__ import annotations

import importlib
import pkgutil
import re
from pathlib import Path

from ... import ai
from ...commands import Intent
from ...helpers import ROOT

FEATURE = "ai"                 # on with the AI (its HELP is Mini's own "ai" entry)
ACTIONS = ["ai_model"]
LOCAL_ONLY = {"ai_model"}      # the AI doesn't pick itself

# Every provider folder, installed or not ("use claude" can then say it isn't installed).
_PROVIDERS = [m for m in (importlib.import_module(f"{__package__.rsplit('.', 1)[0]}.{i.name}")
                          for i in pkgutil.iter_modules([str(Path(__file__).parent.parent)]) if i.name != "aimodel")
              if getattr(m, "chat", None)]
_NAMES = {m.__name__.rsplit(".", 1)[1]: [m.__name__.rsplit(".", 1)[1], *m.SPOKEN] for m in _PROVIDERS}


def _nicknames(name: str, m) -> list[str]:
    """"pro" for deepseek-v4-pro: the words of its known models that aren't its own name (none with one model)."""
    return [] if len(m.KNOWN) < 2 else [w for model in m.KNOWN for w in re.findall(r"[a-z]{2,}", model) if w not in " ".join(_NAMES[name])]


# Only "which ...": "what ai model are you" is a question for the AI itself (the speech bench).
PHRASES = ["which ai are you using", "which model are you using",
           *(f"{v} {the} {how} model" for v in ("use", "switch to") for the in ("the", "a") for how in ("faster", "smarter")),
           *(f"{v} {said}{' ' + nick if nick else ''}" for m in _PROVIDERS for name in [m.__name__.rsplit(".", 1)[1]]
             for said in _NAMES[name][1:] for nick in ["", *_nicknames(name, m)] for v in ("use", "switch to"))]


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.fullmatch(r"(which|what) (ai|model|ai model)( are you using| is this| do you use)?", t):
        return Intent("ai_model", "which")
    if m := re.fullmatch(r"(?:use|switch to)(?: the| a)? (faster|quicker|smarter|better)(?: one| model| ai)?", t):
        return Intent("ai_model", "faster" if m.group(1) in ("faster", "quicker") else "smarter")
    if (m := re.fullmatch(r"(?:use|switch to)(?: the)? (.+?)(?: model)?", t)) and pick(m.group(1)):
        return Intent("ai_model", m.group(1))
    return None


def pick(words: str) -> tuple[str, str] | None:
    """"deep seek pro" -> ("deepseek", "deepseek-v4-pro"); "claude" -> ("claude", ""). None: not an AI."""
    flat = lambda s: re.sub(r"[^a-z0-9]", "", s)
    said = flat(words)
    for m in _PROVIDERS:
        name = m.__name__.rsplit(".", 1)[1]
        for n in map(flat, _NAMES[name]):
            if said.startswith(n):
                rest = said[len(n):]
                model = rest and next((k for k in m.KNOWN if rest in flat(k)), None)
                if not rest or model:
                    return name, model or ""
    if len(said) >= 3:                                  # "use haiku"
        return next(((m.__name__.rsplit(".", 1)[1], k) for m in _PROVIDERS for k in m.KNOWN if said in flat(k)), None)
    return None


def _spoken(model: str) -> str:
    return model.replace("-", " ")


def handle(a, intent: Intent) -> None:
    cfg = a.cfg.setdefault("ai", {})
    order = [p for p in cfg.get("providers", []) if p in ai.providers()]
    label = lambda p: next(m.MODULE.get("label", p) for m in _PROVIDERS if m.__name__.endswith("." + p))
    now = next((p for p in order if ai.ready(p)), order[0] if order else "")
    if intent.target == "which":
        if not now or not ai.ready(now):
            return a.say("None of your AIs is set up yet: add a key under Settings, AI.")
        return a.say(f"{label(now)}, {_spoken(cfg.get(now, {}).get('model', ''))}.")
    if intent.target in ("faster", "smarter"):
        if not now:
            return a.say("There's no AI to switch.")
        known = next(m.KNOWN for m in _PROVIDERS if m.__name__.endswith("." + now))
        current = cfg.get(now, {}).get("model", "")
        i = known.index(current) if current in known else (len(known) if intent.target == "faster" else -1)
        i += -1 if intent.target == "faster" else 1
        if not 0 <= i < len(known):
            return a.say(f"That's already the {'fastest' if intent.target == 'faster' else 'smartest'} "
                         f"{label(now)} model I know.")
        provider, model = now, known[i]
    else:
        provider, model = pick(intent.target)
        if provider not in ai.providers():
            return a.say(f"{label(provider)} isn't installed. Add it with ./install.sh --{provider}.")
    cfg["providers"] = [provider] + [p for p in cfg.get("providers", []) if p != provider]
    changes = {"providers": cfg["providers"]}
    if model:
        cfg.setdefault(provider, {})["model"] = model
        changes[provider] = {"model": model}
    from ... import settings              # not at load: settings needs every skill loaded first
    settings.save_local(ROOT / "config.local.toml", {"ai": changes})
    model = cfg.get(provider, {}).get("model", "")
    why = "" if ai.ready(provider) else " There's no key for it yet: add one under Settings, AI." \
        if ai.providers()[provider].KEY else " It isn't running right now."
    a.say(f"Now using {label(provider)}{', ' + _spoken(model) if model else ''}.{why}")
