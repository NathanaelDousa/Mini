"""The weather skill (Open-Meteo and Apple Maps faked: no network)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

said = []
m = Assistant(load_config(), dry_run=True)
m.say, m.state = said.append, {}
m.cfg["places"] = {"home": "Damrak 1, Amsterdam", "work": "Schiphol"}
from mini.skills import maps
from mini.skills.weather import openmeteo as weather
DATA = {"current": {"temperature_2m": 6.4, "weather_code": 3},
        "daily": {"temperature_2m_min": [3.2, 5], "temperature_2m_max": [8.6, 7], "precipitation_probability_max": [60, 82],
                  "weather_code": [61, 63]}}
check("weather: today", weather.sentence(DATA), "It's 6 degrees and cloudy. Today between 3 and 9, with a 60 percent chance of rain.")
check("weather: tomorrow ('an 82')", weather.sentence(DATA, "tomorrow"),
      "Tomorrow it'll be rainy, between 5 and 7 degrees, with an 82 percent chance of rain.")
looked_up, fetched = [], []
maps.where = lambda addr: looked_up.append(addr) or {"lat": 52.3731, "lon": 4.8922}
weather.forecast = lambda lat, lon: fetched.append((lat, lon)) or DATA
said.clear(); m.handle("what's the weather"); m.handle("will it rain tomorrow")
check("weather: home looked up once, then remembered", looked_up, ["Damrak 1, Amsterdam"])
check("weather: spoken", said[0].startswith("It's 6 degrees") and said[1].startswith("Tomorrow"), True)


finish()
