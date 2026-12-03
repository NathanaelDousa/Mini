"""Is everything Mini needs in place? For GET /health and the panel's Health card.

Each check is {"name", "ok": True | False | None (not needed), "detail", "fix", "open"}: `fix` is a
short hint, `open` a System Settings link the panel can open. Never shows an API key.
Run on request only: the Automation check may make macOS ask for permission the first time.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import skills

PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_"
from .paths import DATA


def item(name: str, ok: bool | None, detail: str, fix: str = "", open: str = "") -> dict:
    return {"name": name, "ok": ok, "detail": detail, "fix": "" if ok else fix, "open": open if ok is False else ""}


AX_CHECK = ("import ctypes; print(int(ctypes.cdll.LoadLibrary('/System/Library/Frameworks/ApplicationServices.framework/"
            "ApplicationServices').AXIsProcessTrusted()))")


def accessibility() -> bool | None:
    """Can Mini (or the app it runs in: Terminal, Mini.app) read and click other apps' menus?"""
    # Asked in a fresh process: a running one keeps its first answer, so "Check again" wouldn't
    # see a permission you just turned on. The child counts as Mini (or Terminal) all the same.
    try:
        out = subprocess.run([sys.executable, "-c", AX_CHECK], capture_output=True, text=True, timeout=5)
        return {"1": True, "0": False}.get(out.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return None


def automation(app: str, start: bool = False) -> bool | None:
    """May Mini script `app`? None: couldn't tell (e.g. Spotify not running: we don't start it)."""
    script = f'tell application "{app}" to get name'
    try:
        out = subprocess.run(["osascript", "-e", script if start else f'if application "{app}" is running then {script}'],
                             capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode == 0:
        return True if out.stdout.strip() else None
    return False if "-1743" in out.stderr else None    # -1743: not allowed to send Apple events


def checks(a) -> list[dict]:
    """`a` is the running Assistant."""
    out = []
    listening = a.q is not None and not a.paused
    silent = listening and time.time() - a.mic_alive > 10   # pure zeros: macOS gives those without permission
    out.append(item("Microphone", None if not listening else not silent,
                    a.mic_name or "not listening (typing mode or paused)",
                    "Allow the microphone for Mini (or Terminal, if you start it there) in System Settings, then restart Mini.",
                    PRIVACY + "Microphone"))
    ax = accessibility()
    out.append(item("Accessibility", ax, "menus of the app in front and moving windows" if ax else "not allowed",
                    "Add Terminal (or Mini) under Accessibility, for menus and windows.", PRIVACY + "Accessibility"))
    for app, feature, why in (("System Events", "goodnight", "quitting apps, the screen"),
                              ("Spotify", "spotify", "music commands")):
        if not a.on(feature):
            continue
        ok = automation(app, start=app == "System Events")       # a background helper: fine to start
        out.append(item(f"Automation: {app}", ok, why if ok else "not allowed" if ok is False else f"couldn't check ({app} not running?)",
                        f"Allow Terminal (or Mini) to control {app} under Automation.", PRIVACY + "Automation"))
    have = {s.NAME for s in skills.SKILLS if s.voice}
    piper, kok = "piper" in have, "kokoro" in have
    tts = a.cfg["assistant"].get("tts", "auto")
    out.append(item("Voices", (tts if tts != "auto" else "piper") in have,
                    f"Kokoro {'yes' if kok else 'no'}, Piper {'yes' if piper else 'no'}, macOS backup yes",
                    "Run the installer again (./install.sh, or mini-setup) to add the voice you picked."))
    swift = shutil.which("xcrun") is not None and subprocess.run(
        ["xcrun", "--find", "swiftc"], capture_output=True).returncode == 0
    out.append(item("Xcode tools", swift, "for Maps, menus, windows and call detection" if swift else "missing",
                    "In Terminal: xcode-select --install"))
    for s in a.skills_on("health"):
        out += s.health(a)
    login = os.environ.get("MINI_LOGIN") == "on"        # set by Mini.app, which runs Mini
    out.append(item("Autostart", login or None, "starts at login" if login else "off",
                    "Optional. In Terminal: ./autostart.sh on (Homebrew: mini-setup)"))
    return out
