"""Travel times with live traffic and places nearby, through Apple Maps (free, no API key).

A tiny Swift helper (ui/Maps.swift) does the asking; it's compiled the first time it's needed.
What's sent to Apple: the addresses involved and what you're looking for ("supermarket").
"""
from __future__ import annotations

from . import helpers


def _ask(*args: str) -> dict | list:
    """Runs the helper; raises RuntimeError with a sayable reason if it can't answer."""
    return helpers.run("maps", *args)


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
