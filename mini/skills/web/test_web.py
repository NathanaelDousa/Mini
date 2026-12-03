"""Opening sites and searching in the browser (nothing is opened: dry run)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

from mini.commands import parse
from mini.skills import web

for text, want in [
        ("open youtube", "https://www.youtube.com"),
        ("open up the browser and search up youtube", "https://www.youtube.com"),
        ("open the browser and search for lofi music", "https://www.google.com/search?q=lofi+music"),
        ("search youtube for lofi music", "https://www.youtube.com/results?search_query=lofi+music"),
        ("search for cheap flights on youtube", "https://www.youtube.com/results?search_query=cheap+flights"),
        ("google the weather in paris", "https://www.google.com/search?q=the+weather+in+paris"),
        ("go to github", "https://github.com"),
        ("open youtube in the browser", "https://www.youtube.com")]:
    got = parse(text)
    check(f"web: {text!r}", web.url(got) if got.action in web.ACTIONS else got.action, want)

for text in ["open brave browser", "open spotify", "what is a search engine"]:
    check(f"web: not {text!r}", parse(text).action in web.ACTIONS, False)

said, opened = [], []
m = Assistant(load_config(), dry_run=True)
m.say, m.mac.open_path = said.append, opened.append
m.handle("search youtube for lofi music")
check("web: says what it does and opens it", (said[-1], opened[-1]),
      ("Searching YouTube for lofi music.", "https://www.youtube.com/results?search_query=lofi+music"))
finish()
