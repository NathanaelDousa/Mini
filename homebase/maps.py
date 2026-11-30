"""Travel times with live traffic and places nearby, through Apple Maps (free, no API key).

A tiny Swift helper (ui/Maps.swift) does the asking; it's compiled the first time it's needed.
What's sent to Apple: the addresses involved and what you're looking for ("supermarket").
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "bin" / "homebase-maps"
SOURCE = ROOT / "ui" / "Maps.swift"


def _ask(*args: str) -> dict | list:
    """Runs the helper; raises RuntimeError with a sayable reason if it can't answer."""
    if not HELPER.exists() or HELPER.stat().st_mtime < SOURCE.stat().st_mtime:
        HELPER.parent.mkdir(exist_ok=True)
        print("  (building the Apple Maps helper, once…)")
        built = subprocess.run(["xcrun", "swiftc", "-O", "-o", str(HELPER), str(SOURCE)], capture_output=True, text=True)
        if built.returncode != 0:
            raise RuntimeError("the maps helper couldn't be built (needs: xcode-select --install)")
    out = subprocess.run([str(HELPER), *args], capture_output=True, text=True, timeout=20)
    try:
        reply = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError("Apple Maps didn't answer")
    if isinstance(reply, dict) and reply.get("error"):
        raise RuntimeError(reply["error"])
    return reply


def eta(origin: str, destination: str) -> dict:
    """{"minutes": 21, "km": 19.0}, with current traffic."""
    return _ask("eta", origin, destination)


def nearby(what: str, around: str) -> list[dict]:
    """Up to 3 places within 10 km, nearest first: [{"name", "km", "address"}]."""
    return _ask("near", what, around)


def distance(km: float) -> str:
    """0.4 -> "400 metres", 2.0 -> "2 kilometres", for speaking."""
    if km < 1:
        return f"{max(100, round(km * 10) * 100)} metres"
    return f"{round(km, 1):g} kilometres"
