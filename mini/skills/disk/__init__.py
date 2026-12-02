""""How much space is left", and a warning once a day when the disk gets full ([disk] warn_gb)."""
import os
import re
import shutil
import subprocess
import time
from datetime import datetime

from ...commands import Intent

FEATURE = "disk"
HELP = ("Disk space", "Warns when the disk gets full", "check disk space", ["how much space is left"])
PHRASES = ["how much space is left", "how much space do i have", "disk space", "how much free space"]
WORDS = {("disk",): "left free"}
AI = "how much space is left"
ACTIONS = ["disk"]

# Finder's "available" space for the path in argv (JavaScript for Automation: no extra package)
FINDER_FREE = ('function run(argv) { ObjC.import("Foundation"); var v = Ref(); '
               '$.NSURL.fileURLWithPath(argv[0]).getResourceValueForKeyError(v, '
               '$.NSURLVolumeAvailableCapacityForImportantUsageKey, null); return v[0].js }')
EVERY = 600                     # seconds between warning checks
_cache = (0.0, 0.0)             # (when, free GB): the panel polls
low, next_check = False, 0.0    # the last check was low; when the next one is due


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.search(r"\b(disk space|storage|space left|free space|how much space)\b", t):
        return Intent("disk")
    return None


def handle(a, intent: Intent) -> None:
    a.say(f"You have {free_gb(a):g} gigabytes free.")


def free_gb(a) -> float:
    """Free space in GB (one decimal), as Finder counts it: including what macOS can clear by itself
    (caches, snapshots). Python's own number is a few GB lower. Cached a minute: the panel polls."""
    global _cache
    if time.time() - _cache[0] < 60:
        return _cache[1]
    path = os.path.expanduser(a.cfg.get("disk", {}).get("path", "/"))
    try:
        out = subprocess.run(["osascript", "-l", "JavaScript", "-e", FINDER_FREE, path],
                             capture_output=True, text=True, timeout=5).stdout
        free = float(out) / 10**9
    except (OSError, ValueError, subprocess.TimeoutExpired):     # not a Mac, or osascript failed
        free = shutil.disk_usage(path).free / 10**9
    _cache = (time.time(), round(free, 1))
    return _cache[1]


def check(a) -> None:
    """Warn at most once a day when free space is below warn_gb (remembered across restarts)."""
    global low
    warn = a.cfg.get("disk", {}).get("warn_gb", 20)
    free = free_gb(a)
    today = datetime.now().date().isoformat()
    was_low, low = low, free < warn      # two low readings (10 minutes apart): not a dip
    if was_low and free < warn and a.state.get("disk_warned_on") != today:
        a.save_state(disk_warned_on=today)
        a.ring("Disk almost full", f"{free:g} GB free", f"Heads up: only {free:g} gigabytes free.", sound=False)
    elif free >= warn + 5 and a.state.get("disk_warned_on"):
        a.save_state(disk_warned_on="")      # space came back: warn again next time it drops


def tick(a, now: float) -> None:
    global next_check
    if now >= next_check:
        next_check = now + EVERY
        check(a)


def status(a) -> dict:
    return {"disk_free_gb": free_gb(a)}


def health(a) -> list:
    from ...health import item
    free, warn = free_gb(a), a.cfg.get("disk", {}).get("warn_gb", 20)
    return [item("Disk", free >= warn, f"{free:g} GB free", "Free up some space (exports and caches add up).")]
