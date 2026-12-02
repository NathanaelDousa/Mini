"""Screen: "go to sleep" (screen off), "lock the screen"."""
import re

from ...commands import Intent

FEATURE = "screen"
HELP = ("Screen", "Sleep and lock", "sleep or lock the screen", ["go to sleep", "lock the screen"])
PHRASES = ["go to sleep", "screen off", "lock", "lock the screen", "lock screen"]
AI = "go to sleep, lock"
ACTIONS = ["sleep", "lock"]


def parse(t: str, guard: bool = True) -> Intent | None:
    # Whole sentences only: "what is a lock screen" is a question, not a reason to lock the Mac.
    if re.fullmatch(r"(go to sleep|sleep|screen off|turn (off the screen|the screen off)|put the (screen|mac) to sleep)( now)?", t):
        return Intent("sleep")
    if re.fullmatch(r"lock( the| my)?( screen| mac| computer)?( now)?", t):
        return Intent("lock")
    return None


def handle(a, intent: Intent) -> None:
    if intent.action == "sleep":
        a.say("Screen off.")
        a.mac.display_sleep()
    else:
        a.mac.lock()
