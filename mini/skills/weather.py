"""Weather for your home: "what's the weather", "will it rain tomorrow" (Open-Meteo, mini/weather.py)."""
import re

from .. import weather
from ..commands import Intent, only_words_of

FEATURE = "weather"
HELP = ("Weather", "Open-Meteo, for your home (online, no key)", "give the weather",
        ["what's the weather", "will it rain tomorrow"])
PHRASES = ["what's the weather", "what is the weather", "how is the weather", "what's the weather like", "weather",
           "the weather", "weather today", "what's the weather today", "weather tomorrow", "what's the weather tomorrow",
           "what is the weather tomorrow", "will it rain", "will it rain today", "will it rain tomorrow",
           "do i need an umbrella"]
WORDS = {("weather", "today"): "outside forecast looking", ("weather", "tomorrow"): "forecast going"}
AI = "what's the weather, weather tomorrow"
ACTIONS = ["weather"]
NEEDS = ["maps"]     # your home's coordinates come from Apple Maps


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.search(r"\b(weather|rain|umbrella|how (cold|warm|hot) is it|temperature)\b", t):
        day = "tomorrow" if "tomorrow" in t else "today"
        if not guard or only_words_of(t, ("weather", day)) or re.search(r"\b(cold|warm|hot|temperature)\b", t):
            return Intent("weather", day)
    return None


def handle(a, intent: Intent) -> None:
    home = a.cfg.get("places", {}).get("home")
    if not home:
        return a.say("Add your home address in Settings, under Places, so I know where to look.")
    try:
        spot = a.state.get("home_coords", {})
        if spot.get("address") != home:               # ask Apple once, then remember it
            from . import maps                        # here: weather only loads when maps is there (NEEDS)
            a.count("maps")
            spot = {"address": home, **maps.where(home)}
            a.save_state(home_coords=spot)
        a.count("weather")
        a.say(weather.sentence(weather.forecast(spot["lat"], spot["lon"]), intent.target))
    except (RuntimeError, OSError, KeyError, ValueError) as e:
        print(f"  (weather: {e})")
        a.say("I couldn't get the weather right now.")
