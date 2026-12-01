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
    """{"minutes": 21, "usual": 17, "km": 19.0, "via": "A10"}: now (with traffic) and on empty roads."""
    return _ask("eta", origin, destination)


def traffic_sentence(trip: str, r: dict) -> str:
    """"Getting to work takes about 21 minutes via the A10, 19 kilometres. It's busy: 4 minutes more than usual." """
    via = f" via {r['via']}" if r.get("via") else ""
    out = f"{trip} takes about {r['minutes']} minutes{via}, {distance(r['km'])}."
    usual = r.get("usual")
    if not usual:
        return out
    extra = r["minutes"] - usual
    if extra <= 1 or extra / usual < 0.1:
        return out + " The roads are clear."
    more = f"{extra} minutes more than usual"
    if extra / usual < 0.3:
        return out + f" There's a little traffic, {more}."
    if extra / usual < 0.6:
        return out + f" It's busy: {more}."
    return out + f" There's heavy traffic: {more}."


def where(address: str) -> dict:
    """{"lat": 52.37, "lon": 4.89} for an address."""
    return _ask("where", address)


def suggest(typed: str, near: str = "") -> list[str]:
    """Addresses and places matching what's typed so far (Apple's type-ahead), closest to `near` first."""
    return _ask("suggest", typed, near)


def nearby(what: str, around: str) -> list[dict]:
    """Up to 3 places within 10 km, nearest first: [{"name", "km", "address"}]."""
    return _ask("near", what, around)


def distance(km: float) -> str:
    """0.4 -> "400 metres", 2.0 -> "2 kilometres", for speaking."""
    if km < 1:
        return f"{max(100, round(km * 10) * 100)} metres"
    return f"{round(km, 1):g} kilometres"
