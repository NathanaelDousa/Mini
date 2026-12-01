"""Small Swift helpers (ui/*.swift) for what Python can't do well on a Mac: Apple Maps, app menus.

Each is compiled the first time it's needed (and again when its source changes) into bin/.
They print one line of JSON; {"error": "..."} means it couldn't, with a reason you can say.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(name: str, *args: str, timeout: float = 20):
    """Runs ui/<Name>.swift as bin/homebase-<name>; raises RuntimeError with a sayable reason."""
    source = ROOT / "ui" / f"{name.capitalize()}.swift"
    binary = ROOT / "bin" / f"homebase-{name}"
    if not binary.exists() or binary.stat().st_mtime < source.stat().st_mtime:
        binary.parent.mkdir(exist_ok=True)
        print(f"  (building the {name} helper, once…)")
        built = subprocess.run(["xcrun", "swiftc", "-O", "-o", str(binary), str(source)], capture_output=True, text=True)
        if built.returncode != 0:
            raise RuntimeError(f"the {name} helper couldn't be built (needs: xcode-select --install)")
    out = subprocess.run([str(binary), *args], capture_output=True, text=True, timeout=timeout)
    try:
        reply = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError(f"the {name} helper didn't answer") from None
    if isinstance(reply, dict) and reply.get("error"):
        raise RuntimeError(reply["error"])
    return reply
