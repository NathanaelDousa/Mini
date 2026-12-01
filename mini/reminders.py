"""Voice reminders and timers.

Understands things like:
  "remind me in twenty minutes to check the export"
  "remind me to call mom in an hour"
  "remind me at five thirty pm to edit the short"
  "set a timer for ten minutes"   /   "timer for half an hour"
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

ONES = {"zero": 0, "oh": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
        "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
        "eighteen": 18, "nineteen": 19, "couple": 2, "few": 3}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
UNITS = {"second": 1, "seconds": 1, "sec": 1, "secs": 1, "minute": 60, "minutes": 60, "min": 60,
         "mins": 60, "hour": 3600, "hours": 3600}

def words_to_number(words: list[str]) -> tuple[float | None, int]:
    """Read a number from the start of `words`. Returns (value, words used)."""
    if not words:
        return None, 0
    w0 = words[0]
    if re.fullmatch(r"\d+(\.\d+)?", w0):
        return float(w0), 1
    if w0 == "half":                                  # "half an hour"
        return 0.5, 2 if len(words) > 1 and words[1] in ("a", "an") else 1
    if w0 == "quarter":                               # "quarter of an hour"
        n = 1 + sum(1 for w in words[1:3] if w in ("of", "a", "an"))
        return 0.25, n
    i, total = 0, 0.0
    if w0 in TENS:
        total, i = TENS[w0], 1
        if i < len(words) and words[i] in ONES and 0 < ONES[words[i]] < 10:
            total += ONES[words[i]]
            i += 1
    elif w0 in ONES:
        total, i = ONES[w0], 1
        if w0 == "couple" and i < len(words) and words[i] == "of":
            i += 1
    else:
        return None, 0
    if words[i:i + 3] == ["and", "a", "half"]:        # "one and a half hours"
        total += 0.5
        i += 3
    return total, i


def parse_duration(text: str) -> tuple[float | None, str]:
    """Find '<number> <unit>' in text. Returns (seconds, text without that part)."""
    words = text.split()
    for start in range(len(words)):
        value, used = words_to_number(words[start:])
        if value is None:
            continue
        j = start + used
        if j < len(words) and words[j] in UNITS:
            seconds = value * UNITS[words[j]]
            cut = start
            if cut > 0 and words[cut - 1] in ("a", "an", "the"):
                cut -= 1
            if cut > 0 and words[cut - 1] in ("in", "for", "after", "and", "on"):   # "and"/"on": misheard "in"
                cut -= 1
            rest = " ".join(words[:cut] + words[j + 1:])
            return seconds, rest
    return None, text


def parse_clock(text: str, now: datetime) -> tuple[datetime | None, str]:
    """Find 'at <time>' in text. Returns (datetime, text without that part)."""
    m = re.search(r"\bat (noon|midnight)\b", text)
    if m:
        h = 12 if m.group(1) == "noon" else 0
        when = now.replace(hour=h, minute=0, second=0, microsecond=0)
        if when <= now:
            when += timedelta(days=1)
        return when, (text[:m.start()] + text[m.end():]).strip()
    m = re.search(r"\bat (\d{1,2})[:.](\d{2})\b", text)
    if m:
        hour, minute, used_text = int(m.group(1)), int(m.group(2)), m.group(0)
        tail = text[m.end():].split()
    else:
        m = re.search(r"\bat ", text)
        if not m:
            return None, text
        words = text[m.end():].split()
        hour, used = words_to_number(words)
        if hour is None or hour != int(hour) or not 0 <= hour <= 23:
            return None, text
        hour, minute = int(hour), 0
        if words[used:used + 1] in (["o'clock"], ["oclock"]):
            used += 1
        else:
            mins, mused = words_to_number(words[used:])
            if mins is not None and mins == int(mins) and 0 <= mins < 60 and \
                    not (used + mused < len(words) and words[used + mused] in UNITS):
                minute, used = int(mins), used + mused
        used_text = "at " + " ".join(words[:used])
        tail = words[used:]
    ampm = tail[0] if tail and tail[0] in ("am", "pm") else None
    if ampm:
        used_text += " " + ampm
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    rest = text.replace(used_text, " ", 1)
    rest = " ".join(rest.split())
    when = now.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
    if ampm is None and hour <= 12:
        # "at five" -> the next five o'clock, morning or evening
        options = [when, when + timedelta(hours=12), when + timedelta(days=1)]
        when = next(o for o in options if o > now)
    elif when <= now:
        when += timedelta(days=1)
    return when, rest


@dataclass
class Reminder:
    id: str
    due: float           # unix timestamp
    message: str


def parse_reminder(text: str, now: datetime | None = None) -> Reminder | None:
    """'remind me in 20 minutes to check the export' -> Reminder (or None)."""
    now = now or datetime.now()
    t = " ".join(re.sub(r"[^\w\s:'.]", " ", text.lower()).split())
    is_timer = "timer" in t
    t = re.sub(r"^(please )?(set |start )?(a )?(timer|remind me|reminder)( for| to| that)?\b", "", t).strip()
    seconds, rest = parse_duration(t)
    if seconds is not None:
        due = now + timedelta(seconds=seconds)
    else:
        due, rest = parse_clock(t, now)
        if due is None:
            return None
    msg = re.sub(r"^(to|that|about|for)\s+", "", rest.strip()).strip()
    msg = re.sub(r"\s+(to|that)$", "", msg).strip()
    msg = msg.replace(" my ", " your ").removeprefix("my ").strip()
    if not msg:
        msg = "Time's up" if is_timer else "This is your reminder"
    return Reminder(uuid.uuid4().hex[:8], due.timestamp(), msg)


def describe(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} second{'s' * (seconds != 1)}"
    if seconds < 3600:
        m = round(seconds / 60)
        return f"{m} minute{'s' * (m != 1)}"
    h, m = divmod(round(seconds / 60), 60)
    out = f"{h} hour{'s' * (h != 1)}"
    return out + (f" and {m} minute{'s' * (m != 1)}" if m else "")


class ReminderStore:
    """Saved to reminders.json so reminders survive a restart."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.items: list[Reminder] = []
        if path.exists():
            try:
                self.items = [Reminder(**r) for r in json.loads(path.read_text())]
            except (json.JSONDecodeError, TypeError):
                self.items = []

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")       # write then swap, so a crash can't wipe the file
        tmp.write_text(json.dumps([asdict(r) for r in self.items], indent=2))
        tmp.replace(self.path)

    def add(self, r: Reminder) -> None:
        with self.lock:
            self.items.append(r)
            self._save()

    def clear(self) -> int:
        with self.lock:
            n = len(self.items)
            self.items = []
            self._save()
            return n

    def remove(self, rid: str) -> bool:
        with self.lock:
            keep = [r for r in self.items if r.id != rid]
            if len(keep) == len(self.items):
                return False
            self.items = keep
            self._save()
            return True

    def upcoming(self) -> list[Reminder]:
        with self.lock:
            return sorted(self.items, key=lambda r: r.due)

    def pop_due(self, now: float | None = None) -> list[Reminder]:
        now = now or time.time()
        with self.lock:
            due = [r for r in self.items if r.due <= now]
            if due:
                self.items = [r for r in self.items if r.due > now]
                self._save()
            return due
