"""Repeating announcements from config, e.g. "post your Short" every Monday and Thursday at 18:00.

  [[schedule]]
  days = ["mon", "thu"]      # leave out for every day
  at = "18:00"
  say = "Time to post your Short."
  do = "edit mode"           # optional: also run a command
"""
from __future__ import annotations

from datetime import datetime

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def due_entries(entries: list[dict], now: datetime, fired: set) -> list[dict]:
    """Entries whose time is this minute. `fired` remembers (entry, date) so each fires once a day."""
    out = []
    for i, e in enumerate(entries):
        days = [d[:3].lower() for d in e.get("days", [])] or DAYS
        try:
            hour, minute = (int(x) for x in str(e.get("at", "")).split(":"))
        except ValueError:                         # at = "6pm" or missing: skip it (and say why once)
            if (i, "bad") not in fired:
                fired.add((i, "bad"))
                print(f"  (schedule entry {i + 1}: 'at' must look like \"18:00\")")
            continue
        key = (i, now.date())
        if DAYS[now.weekday()] in days and (now.hour, now.minute) == (hour, minute) and key not in fired:
            fired.add(key)
            out.append(e)
    return out


FEATURE = "schedule"
_fired: set = set()


def tick(a, now: float) -> None:
    for e in due_entries(a.cfg.get("schedule", []), datetime.now(), _fired):
        if e.get("say"):
            a.ring("Mini", e["say"], e["say"])
        if e.get("do"):
            a.handle(e["do"])
