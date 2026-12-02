"""Volume: "volume up", "turn it down", "mute"."""
import re

from ...commands import Intent

FEATURE = "volume"
HELP = ("Volume", "Up, down, mute", "change the volume", ["volume up", "turn it down", "mute"])
PHRASES = ["volume up", "volume down", "turn it up", "turn it down", "louder", "quieter", "mute", "unmute", "un mute"]
WORDS = {("volume", "up"): "turn raise increase", ("volume", "down"): "turn lower decrease"}
AI = "volume up, volume down, mute, unmute"
ACTIONS = ["volume"]


def parse(t: str, guard: bool = True) -> Intent | None:
    if t in {"mute", "unmute", "un mute"}:
        return Intent("volume", t.replace(" ", ""))
    if re.search(r"\b(volume up|louder|turn it up)\b", t):
        return Intent("volume", "up")
    if re.search(r"\b(volume down|quieter|turn it down)\b", t):
        return Intent("volume", "down")
    return None


def handle(a, intent: Intent) -> None:
    level, muted = a.mac.volume_settings()
    a.mac.volume(intent.target)
    a.undoable("The volume is back.", lambda: a.mac.set_volume(level, muted))
