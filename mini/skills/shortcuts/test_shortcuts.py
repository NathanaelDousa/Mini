"""The shortcuts module: your Apple Shortcuts by name (faked: nothing runs)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

cfg = load_config()
cfg["features"]["ai"] = True
a = Assistant(cfg, dry_run=True)
said = []
a.say = said.append
# ── control inside apps: menus of the app in front, Apple Shortcuts ──
from mini import menus, settings
ITEMS = [["Premiere Pro", "Settings…", "Export..."], ["File", "Save"], ["File", "Export", "Media…"],
         ["File", "Export", "Captions…"], ["File", "Export", "Quick Export as PNG"], ["Edit", "Delete"], ["Edit", "Select All"],
         ["Clip", "Speed/Duration…"], ["File", "Close Project"]]
real_front = menus.front_menus
menus.front_menus = lambda max_age=5, ask=False: ("Premiere Pro", ITEMS)
clicked, shortcuts_ran = [], []
from mini.skills import menus as menu_skill
menu_skill.click = lambda a, path: clicked.append(path)
a.mac.run_shortcut = shortcuts_ran.append
a.shortcuts = ["Add Artwork", "Morning Lights"]
cfg["ai"]["mode"] = "fallback"
for text in ["run shortcut add artwork", "run add artwork", "morning lights"]:
    shortcuts_ran.clear()
    a.handle(text)
    check(f"shortcuts: {text!r} runs it", shortcuts_ran, ["Add Artwork"] if "artwork" in text else ["Morning Lights"])
said.clear(); a.handle("shortcut make coffee")
check("shortcuts: unknown name says so", said, ["I can't find a shortcut called make coffee."])
said.clear(); shortcuts_ran.clear()
a.handle_unlocked("run shortcut add artwork")
check("AI's shortcut pick asks first", (said, shortcuts_ran), (["Run your shortcut Add Artwork? Say yes to confirm."], []))
a.handle("yes")
check("...and runs on yes", shortcuts_ran, ["Add Artwork"])
check("AI may run a shortcut that exists", (aimod.command_ok(a, "run shortcut add artwork"), aimod.command_ok(a, "run shortcut nope")), (True, False))
check("modes can run shortcuts",
      settings.check_commands({"x": {"say": "", "open": [], "phrases": [], "shortcuts": ["Add Artwork"]}}, {}, lambda n: True,
                              lambda n: n in a.shortcuts)["x"]["shortcuts"], ["Add Artwork"])
try:
    settings.check_commands({"x": {"shortcuts": ["Nope"]}}, {}, lambda n: True, lambda n: False)
    check("modes refuse unknown shortcuts", "accepted", "refused")
except ValueError:
    check("modes refuse unknown shortcuts", "refused", "refused")
menus.front_menus = real_front
finish()
