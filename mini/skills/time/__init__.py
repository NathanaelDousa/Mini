"""The time: "what time is it"."""
import re
from datetime import datetime

from ...commands import Intent, only_words_of

FEATURE = "time"
HELP = ("Time", "“What time is it”", "tell the time", ["what time is it"])
PHRASES = ["what time is it", "what's the time", "what is the time", "time"]
WORDS = {("time",): "current clock"}
AI = "what time is it"
ACTIONS = ["time"]


def parse(t: str, guard: bool = True) -> Intent | None:
    # "what time is it in tokyo" is a question for the AI: only the time words count.
    if re.search(r"\btime\b", t) and (not guard or only_words_of(t, ("time",))):
        return Intent("time")
    return None


def handle(a, intent: Intent) -> None:
    a.say(datetime.now().strftime("It is %-H:%M"))
