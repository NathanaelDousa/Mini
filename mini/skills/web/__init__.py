"""Web: "open youtube", "search youtube for lofi music", "google the weather in paris", "search for
cheap flights", also after "open the browser and…". Opens the page in your default browser; nothing
is sent anywhere else."""
from __future__ import annotations

import re
from urllib.parse import quote_plus

from ...commands import Intent

FEATURE = "web"
HELP = ("Web", "“Open YouTube”, “search YouTube for…”, “google…”: in your browser", "search the web",
        ["open youtube", "search youtube for lofi music", "google cheap flights"])
SITES = {"youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
         "github": "https://github.com", "netflix": "https://www.netflix.com", "reddit": "https://www.reddit.com",
         "wikipedia": "https://www.wikipedia.org", "chatgpt": "https://chatgpt.com"}
SEARCH = {"youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
          "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "reddit": "https://www.reddit.com/search/?q=",
          "github": "https://github.com/search?q="}
BROWSER = r"(?:open (?:up )?(?:the |my |a )?(?:web )?(?:browser|brave|safari|chrome)(?: browser)? (?:and |to )?)?"
STARTS = ["search for", "search up", "google", "search youtube for", "search on youtube for", "open the browser and search for",
          "open the browser and search up", "open up the browser and search up", "open up the browser and search for"]
PHRASES = [f"{s} [unk]" for s in STARTS] + [f"open {s}" for s in SITES]
AI = "open youtube, search youtube for <words>, google <words>"
ACTIONS = ["site", "search"]
FREE_TEXT = {"search"}


def parse(t: str, guard: bool = True) -> Intent | None:
    t = re.sub(r" (?:in|on) (?:the |my )?(?:web )?browser$", "", t)
    if m := re.fullmatch(BROWSER + r"(?:open|go to|show me) (?:the )?(\w+?)(?: com| website| site)?", t):
        if m.group(1) in SITES:
            return Intent("site", m.group(1))
    if m := re.fullmatch(BROWSER + r"(?:search|look) (?:up |for )?(\w+) for (.+)", t):
        if m.group(1) in SEARCH:                                  # "search youtube for lofi"
            return Intent("search", f"{m.group(1)}:{m.group(2)}")
    if m := re.fullmatch(BROWSER + r"(?:search (?:up |for )?|google )(.+?)(?: on (\w+))?", t):
        what, where = m.group(1), m.group(2) if m.group(2) in SEARCH else "google"
        if what in SITES and not m.group(2):                      # "search up youtube": the site itself
            return Intent("site", what)
        return Intent("search", f"{where}:{what}")
    return None


def url(intent: Intent) -> str:
    if intent.action == "site":
        return SITES[intent.target]
    where, what = intent.target.split(":", 1)
    return SEARCH[where] + quote_plus(what)


def handle(a, intent: Intent) -> None:
    if intent.action == "site":
        a.say(f"Opening {spoken(intent.target)}.")
    else:
        where, what = intent.target.split(":", 1)
        a.say(f"Searching {spoken(where)} for {what}.")
    a.mac.open_path(url(intent))


def spoken(site: str) -> str:
    return {"youtube": "YouTube", "github": "GitHub", "chatgpt": "ChatGPT"}.get(site, site.capitalize())
