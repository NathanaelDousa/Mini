"""Is everything Mini needs in place? For GET /health and the panel's Health card.

Each check is {"name", "ok": True | False | None (not needed), "detail", "fix", "open"}: `fix` is a
short hint, `open` a System Settings link the panel can open. Never shows an API key.
Run on request only: the Automation check may make macOS ask for permission the first time.
"""
from __future__ import annotations

import ctypes
import shutil
import subprocess
import time
from pathlib import Path

from . import ai, kokoro

PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_"
ROOT = Path(__file__).resolve().parent.parent
AGENT = Path.home() / "Library/LaunchAgents/com.mini-assistant.assistant.plist"


def item(name: str, ok: bool | None, detail: str, fix: str = "", open: str = "") -> dict:
    return {"name": name, "ok": ok, "detail": detail, "fix": "" if ok else fix, "open": open if ok is False else ""}


def accessibility() -> bool | None:
    """Can Mini (or the app it runs in: Terminal, Mini.app) read and click other apps' menus?"""
    try:
        ax = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        return bool(ax.AXIsProcessTrusted())
    except OSError:                                    # not a Mac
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
                    "Allow the microphone for Terminal (or Mini) in System Settings, then restart Mini.",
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
    if a.on("ai"):
        for p in a.cfg.get("ai", {}).get("providers", []):
            ok = ai.ollama_running() if p == "ollama" else bool(ai.api_key(p))
            out.append(item(f"AI: {p}", ok, ("running" if p == "ollama" else "key saved") if ok else
                            ("not running" if p == "ollama" else "no key"),
                            "Install and start it from ollama.com." if p == "ollama" else "Add a key under Settings, AI."))
    piper, kok = a.piper_model() is not None, kokoro.installed(ROOT / "models/kokoro")
    tts = a.cfg["assistant"].get("tts", "auto")
    out.append(item("Voices", piper or tts not in ("auto", "piper"),
                    f"Piper {'yes' if piper else 'no'}, Kokoro {'yes' if kok else 'no'}, macOS backup yes",
                    "Run ./install.sh to add the Piper voice (./install.sh --kokoro for Kokoro)."))
    swift = shutil.which("xcrun") is not None and subprocess.run(
        ["xcrun", "--find", "swiftc"], capture_output=True).returncode == 0
    out.append(item("Xcode tools", swift, "for Maps, menus, windows and call detection" if swift else "missing",
                    "In Terminal: xcode-select --install"))
    free = a.free_gb()
    warn = a.cfg.get("disk", {}).get("warn_gb", 20)
    out.append(item("Disk", free >= warn, f"{free:g} GB free", "Free up some space (exports and caches add up)."))
    for s in a.skills_on("health"):
        out += s.health(a)
    out.append(item("Autostart", AGENT.exists() or None, "starts at login" if AGENT.exists() else "off",
                    "Optional. In Terminal: ./autostart.sh on"))
    return out
