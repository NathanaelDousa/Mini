"""Plain checks, no mic or Mac needed:  python3 tests/test_all.py"""
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from homebase.apps import AppIndex
from homebase.clap import ClapDetector
from homebase.commands import COMMAND_VOCAB, parse
from homebase.main import Assistant, load_config
from homebase.reminders import REMINDER_VOCAB, Reminder, ReminderStore, parse_reminder

fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("✓ " if ok else "✗ ") + name + ("" if ok else f"   got {got!r}, want {want!r}"))


# ── commands ──
PHRASES = Assistant(load_config(), dry_run=True).phrases
for text, action, target in [
    ("open premiere pro", "open", "premiere pro"), ("hey mini launch the editor please", "open", "editor"),
    ("close photoshop", "close", "photoshop"), ("work mode", "custom", "work"),
    ("start edit mode", "custom", "edit"), ("chill", "custom", "chill"),
    ("please show exports", "custom", "exports"), ("turn it up", "volume", "up"), ("mute", "volume", "mute"),
    ("what time is it", "time", ""), ("screen off", "sleep", ""), ("lock", "lock", ""),
    ("never mind", "cancel", ""), ("good night", "goodnight", ""),
    ("what are my reminders", "reminders_list", ""), ("clear my reminders", "reminders_clear", ""),
    ("start a timer for ten minutes", "remind", "start a timer for ten minutes"),
]:
    i = parse(text, PHRASES)
    check(f"parse {text!r}", (i.action, i.target), (action, target))

# Every word of a fixed command must be in the speech grammar, or Vosk can never hear it.
vocab = COMMAND_VOCAB | REMINDER_VOCAB
for phrase in ["turn it up", "turn it down", "screen off", "shut everything down", "hi",
               "okay mini open the app for me now", "show my reminders", "remove my timers"]:
    check(f"vocab covers {phrase!r}", [w for w in phrase.split() if w not in vocab], [])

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
]:
    r = parse_reminder(text, now)
    check(f"reminder {text!r}", (round((r.due - now.timestamp()) / 60), r.message), (mins, msg))
check("reminder without a time", parse_reminder("remind me to stretch", now), None)

with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "reminders.json"
    s = ReminderStore(path)
    s.add(Reminder("a", 100, "past"))
    s.add(Reminder("b", 9e12, "future"))
    check("pop_due returns due ones", [r.id for r in s.pop_due(now=200)], ["a"])
    check("store survives reload", [r.id for r in ReminderStore(path).items], ["b"])

# ── clap detector (synthetic audio, 16 kHz, 512-sample blocks) ──
RATE, BLOCK = 16000, 512


def run_claps(times, length=0.01, seconds=3.0):
    audio = (np.random.default_rng(0).normal(0, 300, int(RATE * seconds))).astype(np.int16)
    for t in times:
        a = int(t * RATE)
        audio[a:a + int(length * RATE)] = 25000
    det = ClapDetector(RATE, BLOCK)
    return [e for i in range(0, len(audio) - BLOCK, BLOCK) if (e := det.feed(audio[i:i + BLOCK]))]


check("clap: double", run_claps([0.5, 0.9]), ["double"])
check("clap: triple", run_claps([0.5, 0.9, 1.3]), ["triple"])
check("clap: single ignored", run_claps([0.5]), [])
check("clap: too far apart", run_claps([0.5, 1.8]), [])
check("clap: long noise ignored", run_claps([0.5, 0.9], length=0.5), [])

# ── apps ──
APPS = ["Adobe Photoshop 2026", "Adobe Photoshop 2027", "Adobe Premiere Pro 2026", "Adobe Media Encoder 2026",
        "Visual Studio Code", "Brave Browser", "Claude", "OBS", "Spotify", "Finder"]
idx = AppIndex(APPS, load_config()["aliases"])
for q, want in [("photoshop", "Adobe Photoshop 2027"), ("premier pro", "Adobe Premiere Pro 2026"),
                ("editor", "Visual Studio Code"), ("cloud", "Claude"), ("o b s", "OBS"),
                ("media encoder", "Adobe Media Encoder 2026"), ("banana", None)]:
    check(f"resolve {q!r}", idx.resolve(q), want)

# ── goodnight (dry run): quits once, keeps keep_open, and the next wake unmutes ──
a = Assistant(load_config(), dry_run=True)
calls = []
a.mac._run = lambda *cmd, wait=True: calls.append(cmd)
a.goodnight(confirm=False)
quit_cmd = next(c for c in calls if "JavaScript" in c)
check("goodnight quits the right apps", sorted(quit_cmd[5:]), ["Adobe Premiere Pro 2026", "Brave Browser"])
calls.clear()
a.unmute_after_goodnight()
check("wake after goodnight unmutes", any("without output muted" in " ".join(c) for c in calls), True)

# ── features and custom commands ──
cfg = load_config()
cfg["features"]["apps"] = False
cfg["commands"]["goodnight"] = {"say": "Not yet", "run": "echo custom"}
a = Assistant(cfg, dry_run=True)
calls.clear()
a.mac._run = lambda *cmd, wait=True: calls.append(cmd)
a.handle("open spotify")
check("feature off: open is ignored", [c[0] for c in calls], ["say"])
check("feature off: says not understood", calls[0][-1], cfg["assistant"]["not_understood"])
ran = []
a.mac.run_shell = ran.append
calls.clear()
a.handle("goodnight")
check("custom command overrides built-in", (calls[0][-1], ran), ("Not yet", ["echo custom"]))

# ── HTTP endpoint ──
import json
import urllib.error
import urllib.request

from homebase import server
from homebase.main import send


def post(port, body, headers):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/do", data=body, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


JSON = {"Content-Type": "application/json"}
a = Assistant(load_config(), dry_run=True)
srv = server.start(a.handle, port=0)
port = srv.server_address[1]
check("http: runs a command", post(port, b'{"text": "work mode"}', JSON),
      (200, {"heard": "work mode", "action": "custom", "target": "work"}))
check("http: refuses non-JSON (browser forms)", post(port, b'text=goodnight', {})[0], 415)
check("http: refuses foreign Host (DNS rebinding)", post(port, b'{"text": "x"}', {**JSON, "Host": "evil.com"})[0], 403)
check("http: refuses bad JSON", post(port, b'{nope', JSON)[0], 400)
check("--do sends to the running HOMEBASE", send({"http": {"port": port}}, "chill")["target"], "chill")
srv.shutdown()

srv = server.start(a.handle, port=0, token="s3cret")
port = srv.server_address[1]
check("http: token required when set", post(port, b'{"text": "chill"}', JSON)[0], 401)
check("http: right token works", post(port, b'{"text": "chill"}', {**JSON, "X-Homebase-Token": "s3cret"})[0], 200)
srv.shutdown()
try:
    server.start(a.handle, host="0.0.0.0", port=0)
    check("http: open to network without token is refused", "started", "refused")
except SystemExit:
    check("http: open to network without token is refused", "refused", "refused")

print(f"\nFAILS: {fails}")
sys.exit(fails > 0)
