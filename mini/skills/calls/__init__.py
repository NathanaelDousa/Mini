"""Call pause: while a call app uses the mic (ui/Calls.swift), the wake word rests until it hangs
up, so talk in a call can't wake Mini. Claps and reminders keep working. Part of the wake word
([wake] pause_in_calls); "not in a call" from the menu bar is Assistant.ignore_call()."""
import subprocess
import time

from ... import helpers

FEATURE = "wake"
next_check = 0.0


def watching(a) -> bool:
    return a.q is not None and a.cfg.get("wake", {}).get("pause_in_calls", True)


def tick(a, now: float) -> None:
    global next_check
    if watching(a) and now >= next_check:
        next_check = now + 3
        check(a)


def check(a) -> None:
    global next_check
    try:
        app = helpers.run("calls", timeout=5)["app"]
    except (RuntimeError, OSError, subprocess.TimeoutExpired, KeyError, TypeError) as e:
        print(f"  (call check: {e})")
        next_check = time.time() + 300     # e.g. no Xcode tools: don't retry every 3 s
        return
    if not app:
        a.call_ignored = ""                        # it let go of the mic: a next call counts again
    if app == a.call_ignored:                      # you said you're not in a call (menu bar)
        app = ""
    # Into a call only after two readings in a row (an app can grab the mic for a moment); out at once
    seen, a.call_seen = a.call_seen, app
    if app and app != seen:
        return
    if app != a.in_call:
        print(f"📞 in a call ({app}): wake word paused" if app else "📞 call ended: wake word on")
        a.in_call = app
