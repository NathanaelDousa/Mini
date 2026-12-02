"""Maps: "how long to get home", "where is the nearest supermarket", and address suggestions in the
panel. Travel times with live traffic and places nearby, through Apple Maps (free, no API key).

A tiny Swift helper (ui/Maps.swift) does the asking; it's compiled the first time it's needed.
What's sent to Apple: the addresses involved and what you're looking for ("supermarket").
"""
from __future__ import annotations

import re

from ... import helpers
from ...commands import Intent

FEATURE = "maps"
HELP = ("Traffic & places", "Apple Maps: travel times, nearest shops", "check traffic",
        ["how long to get home", "where is the nearest supermarket"])
STARTS = ["where is the nearest", "nearest", "find the nearest", "closest", "where is the closest"]
PHRASES = [f"{s} [unk]" for s in STARTS] + [
    "how is the traffic to work", "traffic to work", "how long to work", "how long to get to work",
    "how long does it take to get to work", "how long to get home", "how long does it take to get home",
    "how is the traffic home", "how long is the drive home"]
AI = "how long to work, how long to get home, nearest <kind of place>"
ACTIONS = ["traffic", "near"]
FREE_TEXT = {"near"}
SETTINGS = {"places": {"home": str, "work": str}}
ORDER = 20          # after reminders, before projects and the other skills: "nearest storage unit" is a place


def parse(t: str, guard: bool = True) -> Intent | None:
    # Only your saved places ([places] home/work): "how long to boil an egg" is a question for the AI.
    m = (re.search(r"\b(?:traffic|how long|how far|drive|commute)\b.*?\bto (?:get |go |drive )?(?:to )?(?:the |my )?(home|work)$", t)
         or re.search(r"\b(?:traffic|drive|commute|how long)\b.*?\b(home|work)$", t))
    if m:
        return Intent("traffic", m.group(1))
    # Not "the nearest star to earth": a place relative to something else is a question for the AI.
    m = (re.search(r"\b(?:nearest|closest)\s+((?:(?! to | from | in the ).)+)$", t)
         or re.search(r"^(?:find|where s|where is|is there)?\s*(?:a |an |the )?(.+?)\s+(?:nearby|near me|near here|close by|around here)$", t))
    return Intent("near", m.group(1)) if m else None


def handle(a, intent: Intent) -> None:
    (traffic if intent.action == "traffic" else nearest)(a, intent.target)


def traffic(a, where: str) -> None:
    places = a.cfg.get("places", {})
    if not places.get(where):
        return a.say(f"I don't know where {where} is. Add it in Settings, under Places.")
    start = places.get("work") if where == "home" else places.get("home")
    if not start:
        return a.say(f"Add your {'work' if where == 'home' else 'home'} address in Settings first.")
    try:
        a.count("maps")
        r = eta(start, places[where])
    except (RuntimeError, OSError) as e:
        return a.say(f"I couldn't check the traffic: {e}.")
    a.say(traffic_sentence("Getting home" if where == "home" else f"Getting to {where}", r))


def nearest(a, what: str) -> None:
    home = a.cfg.get("places", {}).get("home")
    if not home:
        return a.say("Add your home address in Settings first, so I know where to look.")
    try:
        a.count("maps")
        found = nearby(what, home)
    except (RuntimeError, OSError) as e:
        return a.say(f"I couldn't search the map: {e}.")
    if not found:
        return a.say(f"I couldn't find a {what} within 10 kilometres.")
    first = found[0]
    where = f", on {first['address']}" if first["address"] else ""
    also = f" There's also {found[1]['name']}, {distance(found[1]['km'])} away." if len(found) > 1 else ""
    a.say(f"The nearest {what} is {first['name']}, {distance(first['km'])} away{where}.{also}")


def suggest_places(a, typed: str, near: str = "") -> list[str]:
    """For the panel's address fields (POST /suggest): Apple's suggestions while you type (what you typed goes to Apple)."""
    typed, near = typed.strip()[:100], near.strip()[:150]
    if len(typed) < 3 or not a.on("maps"):
        return []
    try:
        a.count("maps")
        return suggest(typed, near)
    except (RuntimeError, OSError) as e:
        print(f"  (address suggestions: {e})")
        return []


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
