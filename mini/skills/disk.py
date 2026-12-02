"""Disk space: "how much space is left". (The low-space warning runs in main.py's background loop.)"""
import re

from ..commands import Intent

FEATURE = "disk"
HELP = ("Disk space", "Warns when the disk gets full", "check disk space", ["how much space is left"])
PHRASES = ["how much space is left", "how much space do i have", "disk space", "how much free space"]
WORDS = {("disk",): "left free"}
AI = "how much space is left"
ACTIONS = ["disk"]


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.search(r"\b(disk space|storage|space left|free space|how much space)\b", t):
        return Intent("disk")
    return None


def handle(a, intent: Intent) -> None:
    a.say(f"You have {a.free_gb():g} gigabytes free.")
