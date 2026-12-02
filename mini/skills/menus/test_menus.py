"""The app menus module: menus of the app in front (faked: no Accessibility needed)."""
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
for text, want_click, want_said in [
    ("save", ["File", "Save"], []),
    ("export media", ["File", "Export", "Media…"], []),                 # just the item's words
    ("click speed duration", ["Clip", "Speed/Duration…"], []),
    ("click delete", ["Edit", "Delete"], []),                            # exact name you said: no question
    ("click close the project", None, ["Close Project, in Premiere Pro? Say yes to confirm."]),   # fuzzy + risky
]:
    clicked.clear(); said.clear()
    a.handle(text)
    check(f"menus: {text!r} -> clicks {want_click}, says {want_said}", (clicked[:1] or [None])[0], want_click)
    check(f"menus: {text!r} says {want_said}", said, want_said)
clicked.clear(); said.clear()
a.handle("yes")
check("menus: 'yes' clicks what it asked about", clicked, [["File", "Close Project"]])
a.handle("yes")
check("menus: a second 'yes' does nothing (and stays quiet)", (clicked, said), ([["File", "Close Project"]], []))
a.handle("click close the project"); clicked.clear()
a.handle("what time is it"); a.handle("yes")
check("menus: another command in between cancels the question", clicked, [])
said.clear(); clicked.clear()
a.handle("click export")
check("menus: a submenu's name lists its items (not the app menu's Settings > Export)",
      (said, clicked), (["Export: Media, Captions, Quick Export as PNG. Which one?"], []))
a.handle("captions")
check("menus: ...then your answer picks one", clicked, [["File", "Export", "Captions…"]])
clicked.clear(); a.handle("click quick export")
check("menus: the start of a long name is enough", clicked, [["File", "Export", "Quick Export as PNG"]])
check("AI may click a menu item that exists", aimod.command_ok(a, "click file > export > media…"), True)
check("AI may not click one that doesn't", aimod.command_ok(a, "click file > format hard drive"), False)
said.clear(); clicked.clear()
a.handle_unlocked("click edit > delete")
check("AI's risky pick still asks first", (said, clicked), (["Delete, in Premiere Pro? Say yes to confirm."], []))
a.pending_confirm = None
check("AI gets the front app's menus", "Premiere Pro" in aimod.ai_prompt(a) and "File > Export > Media…" in aimod.ai_prompt(a), True)
menus.front_menus = real_front
finish()
