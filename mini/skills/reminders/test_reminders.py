"""The reminders skill: reading times, the store, the commands."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

# ── reminders ──
now = datetime(2026, 11, 30, 14, 0)
for text, mins, msg in [
    ("remind me in twenty minutes to check the export", 20, "check the export"),
    ("remind me to call my mom in an hour", 60, "call your mom"),
    ("set a timer for ten minutes", 10, "Time's up"),
    ("start a timer for five minutes", 5, "Time's up"),
    ("timer for half an hour", 30, "Time's up"),
    ("remind me at five thirty pm to edit the short", 210, "edit the short"),
    ("remind me at 9:15 to stretch", 7 * 60 + 15, "stretch"),   # next 9:15 is 21:15
    ("remind me and ten minutes to check the export", 10, "check the export"),   # misheard "in"
]:
    r = parse_reminder(text, now)
    check(f"reminder {text!r}", (round((r.due - now.timestamp()) / 60), r.message), (mins, msg))
check("reminder without a time", parse_reminder("remind me to stretch", now), None)

with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "reminders.json"
    s = ReminderStore(path)
    s.add(Reminder("a", 100, "past"))
    s.add(Reminder("b", 9e12, "future"))
    check("due() returns due ones and keeps them until removed", ([r.id for r in s.due(now=200)], len(s.items)), (["a"], 2))
    s.remove("a")
    check("store survives reload", [r.id for r in ReminderStore(path).items], ["b"])

# ── the reminders skill ──
for text in ["remind me in ten minutes to drive to work", "remind me in an hour to find the nearest bakery"]:
    check(f"reminder, not maps: {text!r}", parse(text, PHRASES).action, "remind")
ra = Assistant(load_config(), dry_run=True)
rsaid = []
ra.say = rsaid.append
ra.handle("remind me in ten minutes to stretch"); ra.handle("what are my reminders")
check("reminders: set, then listed", (rsaid[0], rsaid[1].startswith("stretch, in")), ("OK, I'll remind you in 10 minutes.", True))
check("reminders: in status for the panel", [r["message"] for r in ra.status()["reminders"]], ["stretch"])
check("AI may set a reminder only with a time", (aimod.command_ok(ra, "remind me in five minutes to stretch"),
                                                 aimod.command_ok(ra, "remind me to stretch")), (True, False))
ra.handle("clear my reminders")
check("reminders: cleared", (rsaid[-1], remskill.store.items), ("Cleared 1 reminder.", []))
ra.cfg["features"]["reminders"] = False
check("reminders off: not in status", "reminders" in ra.status(), False)

finish()
