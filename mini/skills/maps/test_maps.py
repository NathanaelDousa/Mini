"""The maps skill: traffic, nearest place, address suggestions (Apple Maps faked: no network)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

said = []
from mini.skills import maps

for text, action, target in [
    ("how's the traffic to work", "traffic", "work"), ("how long to get home", "traffic", "home"),
    ("how long does it take to drive to work", "traffic", "work"), ("how long is the drive home", "traffic", "home"),
    ("where's the nearest supermarket", "near", "supermarket"), ("find a pharmacy nearby", "near", "pharmacy"),
    ("closest gas station", "near", "gas station"), ("what time is it", "time", ""),
]:
    i = parse(text, PHRASES)
    check(f"parse {text!r}", (i.action, i.target), (action, target))

said.clear()
m = Assistant(load_config(), dry_run=True)
m.say = said.append
m.cfg["places"] = {"home": "", "work": ""}
m.handle("how's the traffic to work")
m.handle("nearest supermarket")
check("maps: asks for addresses first", said, ["I don't know where work is. Add it in Settings, under Places.",
                                               "Add your home address in Settings first, so I know where to look."])
m.cfg["places"] = {"home": "Damrak 1, Amsterdam", "work": "Schiphol"}
asked = []
maps.eta = lambda a, b: asked.append((a, b)) or {"minutes": 21, "usual": 16, "km": 19.0, "via": "A10"}
maps.nearby = lambda what, around: [{"name": "Albert Heijn", "km": 0.3, "address": "Prins Hendrikkade 20"},
                                    {"name": "AH to go", "km": 0.1 + 0.4, "address": ""}]
said.clear()
m.handle("how's the traffic to work")
m.handle("how long to get home")
m.handle("where's the nearest supermarket")
check("maps: from home to work, and from work to home", asked,
      [("Damrak 1, Amsterdam", "Schiphol"), ("Schiphol", "Damrak 1, Amsterdam")])
check("maps: spoken answers", said, [
    "Getting to work takes about 21 minutes via A10, 19 kilometres. It's busy: 5 minutes more than usual.",
    "Getting home takes about 21 minutes via A10, 19 kilometres. It's busy: 5 minutes more than usual.",
    "The nearest supermarket is Albert Heijn, 300 metres away, on Prins Hendrikkade 20. There's also AH to go, 500 metres away."])
for now, usual, want in [(10, 10, "The roads are clear."), (11, 10, "The roads are clear."),
                         (12, 10, "There's a little traffic, 2 minutes more than usual."),
                         (20, 10, "There's heavy traffic: 10 minutes more than usual.")]:
    check(f"traffic: {now} min vs {usual} usual -> {want!r}",
          maps.traffic_sentence("Trip", {"minutes": now, "usual": usual, "km": 5}).endswith(want), True)
typed = []
maps.suggest = lambda q, near: typed.append((q, near)) or ["Damrak 1, Amsterdam, Netherlands"]
check("places: suggestions while typing, near the other address",
      (maps.suggest_places(m, "damrak 1", "Schiphol"), typed), (["Damrak 1, Amsterdam, Netherlands"], [("damrak 1", "Schiphol")]))
check("places: no lookup for 1-2 letters", maps.suggest_places(m, "da"), [])
check("places: long input is cut off", typed.clear() or (maps.suggest_places(m, "x" * 500), len(typed[0][0]))[1], 100)
def fail(*_):
    raise RuntimeError("Apple Maps didn't answer")
maps.eta = fail
maps.suggest = fail
check("places: Apple Maps down -> no suggestions, no crash", maps.suggest_places(m, "damrak 1"), [])
said.clear()
m.handle("how long to work")
check("maps: says what went wrong", said, ["I couldn't check the traffic: Apple Maps didn't answer."])

finish()
