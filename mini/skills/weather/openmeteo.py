"""The weather at home, from Open-Meteo (free, no API key or account; open-meteo.com).

What's sent: your home's coordinates, rounded to about a kilometre (never the address).
"""
from __future__ import annotations

import json
import urllib.request

URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&timezone=auto&forecast_days=2"
       "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,"
       "precipitation_probability_max,weather_code")

# WMO weather codes -> words to say
CODES = [(0, "clear"), (1, "mostly clear"), (2, "partly cloudy"), (3, "cloudy"), (48, "foggy"), (57, "drizzly"),
         (67, "rainy"), (77, "snowy"), (82, "showery"), (86, "snowy"), (99, "stormy")]


def words(code: int) -> str:
    return next((w for top, w in CODES if code <= top), "unsettled")


def forecast(lat: float, lon: float) -> dict:
    with urllib.request.urlopen(URL.format(lat=round(lat, 2), lon=round(lon, 2)), timeout=8) as r:
        return json.load(r)


def sentence(data: dict, day: str = "today") -> str:
    """"It's 6 degrees and cloudy. Today between 3 and 9, with a 60 percent chance of rain." """
    d = data["daily"]
    i = 1 if day == "tomorrow" else 0
    low, high = round(d["temperature_2m_min"][i]), round(d["temperature_2m_max"][i])
    rain = d["precipitation_probability_max"][i] or 0
    article = "an" if str(rain).startswith("8") or rain in (11, 18) else "a"     # an 82, a 60
    rain_part = (f", with {article} {rain} percent chance of rain" if rain >= 20 else ", and it should stay dry")
    if i == 1:
        return f"Tomorrow it'll be {words(d['weather_code'][1])}, between {low} and {high} degrees{rain_part}."
    now = data["current"]
    return (f"It's {round(now['temperature_2m'])} degrees and {words(now['weather_code'])}. "
            f"Today between {low} and {high}{rain_part}.")
