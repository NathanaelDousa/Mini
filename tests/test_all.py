"""Plain checks, no mic or Mac needed:  python3 tests/test_all.py"""
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mini.apps import AppIndex
from mini.clap import ClapDetector
from mini.commands import grammar_phrases, parse, snap
from mini.main import Assistant, load_config

# Tests must never write the real state.json (chart, recent activity, disk warning).
_real_save_state = Assistant.save_state
Assistant.save_state = lambda self, **changes: self.state.update(changes)
# The same apps on every Mac (and on CI): what's installed here mustn't change the results.
INSTALLED = ["Adobe Photoshop 2026", "Adobe Premiere Pro 2026", "Adobe Media Encoder 2026", "Visual Studio Code",
             "Brave Browser", "Claude", "OBS", "Spotify", "Finder", "Terminal", "Docker", "Safari", "Elgato Stream Deck"]
# Never the real news feeds: tests fake them (see "news" below).
from mini.skills import news
news._get = lambda url: (_ for _ in ()).throw(OSError("no network in tests"))
AppIndex.from_system = classmethod(lambda cls, aliases=None: cls(INSTALLED, aliases))
from mini.reminders import Reminder, ReminderStore, parse_reminder

fails = 0


def _crashed(kind, err, tb):            # a crash must never look like a finished run
    traceback.print_exception(kind, err, tb)
    print(f"\nCRASHED after {checks} checks (FAILS so far: {fails}): the checks after this never ran")
    sys.exit(2)
sys.excepthook = _crashed
checks = 0


def check(name, got, want):
    global fails, checks
    checks += 1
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

# Every phrase the speech grammar allows must parse to a real command (not the "open" fallback).
PH = grammar_phrases([], list(PHRASES))
check("every fixed grammar phrase parses",
      [p for p in PH if "[unk]" not in p and p not in ("and", "then", "and then", "also")   # glue between commands
       and parse(p, PHRASES).action in ("open", "unknown") and parse(p, PHRASES).target != "it"], [])
check("snap: blended words -> closest phrase", snap("whats play", PH), "what's playing")
check("snap: leaves reminders alone", snap("remind me in ten minutes", PH), "remind me in ten minutes")

# Near-misses map to the command; questions with a command word in them don't.
for text, want in [("turn the music off", ("music", "pause")), ("raise the volume", ("volume", "up")),
                   ("what's the weather like outside", ("weather", "today")), ("music", ("open", "music")),
                   ("what's the difference between rain and snow", ("open", "what s the difference between rain and snow")),
                   ("what time is it in tokyo", ("open", "what time is it in tokyo")),
                   ("what's the latest deepseek model", ("open", "what s the latest deepseek model"))]:
    i = parse(text, PHRASES)
    check(f"near-miss {text!r}", (i.action, i.target), want)

# The grammar presses questions into its own words: a weak sentence is "[unk]", not a command.
import types
from mini.voice import Voice
v = types.SimpleNamespace(wake_phrase="hey mini", custom=PHRASES, command_conf=0.8)
w = lambda text, conf=1.0: {"text": text, "result": [{"word": x, "conf": conf} for x in text.split()]}
for result, want in [(w("hey mini what's the [unk]"), True), (w("hey mini what time is it"), False),
                     (w("hey mini how is the weather [unk]"), False), (w("hey mini remind me [unk]"), False),
                     (w("next playing weather code", 0.65), True), ("what is the [unk]", True)]:
    check(f"weak grammar sentence {result if isinstance(result, str) else result['text']!r}", Voice.weak(v, result), want)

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

# ── clap detector (synthetic audio, 16 kHz, 512-sample blocks) ──
RATE, BLOCK = 16000, 512


def run_claps(times, length=0.01, seconds=3.0, level=25000, bed=None, tone=False):
    """Claps are bursts of noise (sharp); tone=True makes voice-like low bursts instead."""
    rng = np.random.default_rng(0)
    audio = rng.normal(0, 300, int(RATE * seconds))
    if bed:                                   # (start, end, level): steady talking-like hum
        n = int(bed[1] * RATE) - int(bed[0] * RATE)
        audio[int(bed[0] * RATE):int(bed[1] * RATE)] += bed[2] * np.sin(np.arange(n) * 2 * np.pi * 180 / RATE)
    for t in times:
        a, n = int(t * RATE), int(length * RATE)
        burst = np.sin(np.arange(n) * 2 * np.pi * 220 / RATE) if tone else np.clip(rng.normal(0, 0.4, n), -1, 1)
        audio[a:a + n] = level * burst
    audio = np.clip(audio, -32768, 32767).astype(np.int16)
    det = ClapDetector(RATE, BLOCK)
    return [e for i in range(0, len(audio) - BLOCK, BLOCK) if (e := det.feed(audio[i:i + BLOCK]))]


check("clap: double", run_claps([0.5, 0.9]), ["double"])
check("clap: triple", run_claps([0.5, 0.9, 1.3]), ["triple"])
check("clap: single ignored", run_claps([0.5]), [])
check("clap: too far apart", run_claps([0.5, 1.8]), [])
check("clap: long noise ignored", run_claps([0.5, 0.9], length=0.5), [])
check("clap: typing burst (6 taps) ignored", run_claps([0.3, 0.5, 0.7, 0.9, 1.1, 1.3]), [])
check("clap: loud syllables while talking ignored",
      run_claps([0.6, 1.0], length=0.08, level=16000, bed=(0.3, 1.5, 6000), tone=True), [])
check("clap: loud word starts after silence ignored (too dull)",
      run_claps([0.5, 0.9], length=0.06, level=20000, tone=True), [])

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
import socket
import urllib.error
import urllib.request

from mini import server
from mini.main import send


def post(port, body, headers):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/do", data=body, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


JSON = {"Content-Type": "application/json"}
a = Assistant(load_config(), dry_run=True)
srv = server.start(a, port=0)
port = srv.server_address[1]
check("http: runs a command", post(port, b'{"text": "work mode"}', JSON),
      (200, {"heard": "work mode", "action": "custom", "target": "work"}))
check("http: refuses non-JSON (browser forms)", post(port, b'text=goodnight', {})[0], 415)
check("http: refuses foreign Host (DNS rebinding)", post(port, b'{"text": "x"}', {**JSON, "Host": "evil.com"})[0], 403)
check("http: refuses bad JSON", post(port, b'{nope', JSON)[0], 400)


def get(port, path, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                                           headers=headers or {})) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


code, body = get(port, "/status")
st = json.loads(body)
check("http: status lists commands and what was just heard",
      (code, "work" in [c["name"] for c in st["commands"]], st["recent"][-1].get("said") is not None), (200, True, True))
check("http: panel page is served", (get(port, "/")[0], b"<title>Mini</title>" in get(port, "/")[1]), (200, True))
check("http: status refuses foreign Host", get(port, "/status", {"Host": "evil.com"})[0], 403)
req = urllib.request.Request(f"http://127.0.0.1:{port}/pause", data=b'{"paused": true}', headers=JSON)
urllib.request.urlopen(req).read()
check("http: pause turns the mic off", (a.paused, json.loads(get(port, "/status")[1])["paused"]), (True, True))
a.set_paused(False)
check("--do sends to the running Mini", send({"http": {"port": port}}, "chill")["target"], "chill")
code, body = get(port, "/health")
names = [c["name"] for c in json.loads(body)["checks"]] if code == 200 else []
check("http: health lists the checks", ("Microphone" in names, "Accessibility" in names, "Disk" in names), (True, True, True))
check("http: health never shows a key", any(k in body for k in (b"sk-", b"api_key")), False)
check("http: setup gives the live mic state", {"level", "sound", "wake"} <= set(json.loads(get(port, "/setup")[1])), True)
for url, want in [("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone", 200),
                  ("file:///etc/passwd", 400), ("x-apple.systempreferences:com.apple.preference.security?Privacy_X;rm", 400)]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/open", data=json.dumps({"url": url}).encode(), headers=JSON)
    try:
        code = urllib.request.urlopen(req).status
    except urllib.error.HTTPError as e:
        code = e.code
    check(f"http: /open only opens System Settings ({url[:30]}…)", code, want)
a.watch(np.array([[0], [16384]], dtype=np.int16), types.SimpleNamespace(last_sound=(0.6, 20, 0.8, True)))
check("setup: level and last clap", (a.live["level"], a.live["sound"]["clap"]), (0.5, True))
a.watch_wake({"result": [{"word": "hey", "conf": 1.0}, {"word": "mini", "conf": 0.83}]})
check("setup: wake word confidence", a.live["wake"]["conf"], 0.83)
srv.shutdown()

srv = server.start(a, port=0, token="s3cret")
port = srv.server_address[1]
check("http: token required when set", post(port, b'{"text": "chill"}', JSON)[0], 401)
check("http: right token works", post(port, b'{"text": "chill"}', {**JSON, "X-Mini-Token": "s3cret"})[0], 200)
check("http: status needs the token too", get(port, "/status")[0], 401)
check("http: the panel page itself doesn't", get(port, "/")[0], 200)
check("http: panel opens with ?token=... (for other devices)", get(port, "/?token=s3cret")[0], 200)
srv.shutdown()
try:
    server.start(a, host="0.0.0.0", port=0)
    check("http: open to network without token is refused", "started", "refused")
except SystemExit:
    check("http: open to network without token is refused", "refused", "refused")

# ── phase 1 + 2: music, disk, schedule, exports, projects ──
from datetime import timedelta
import os

from mini.exports import ExportWatcher, spoken_name
from mini.projects import create_project
from mini.schedule import due_entries

for text, action, target in [
    ("next song", "music", "next"), ("skip", "music", "next"), ("previous track", "music", "previous"),
    ("pause the music", "music", "pause"), ("stop the music", "music", "pause"), ("play music", "music", "play"),
    ("what's playing", "music", "now"), ("whats playing", "music", "now"), ("un mute", "volume", "unmute"), ("what song is this", "music", "now"),
    ("stop spotify", "music", "pause"), ("quit spotify", "close", "spotify"),
    ("how much space is left", "disk", ""), ("disk space", "disk", ""),
    ("new project retro mac", "project", "retro mac"), ("create a new project called vhs intro", "project", "vhs intro"),
    ("new project", "project", ""),
]:
    i = parse(text, PHRASES)
    check(f"parse {text!r}", (i.action, i.target), (action, target))
mon_18 = datetime(2026, 11, 30, 18, 0)         # a Monday
entries = [{"days": ["mon", "thu"], "at": "18:00", "say": "post"}, {"at": "9:30", "say": "stretch"}]
fired = set()
check("schedule: fires on its day and time", [e["say"] for e in due_entries(entries, mon_18, fired)], ["post"])
check("schedule: only once per day", due_entries(entries, mon_18, fired), [])
check("schedule: not on other days", due_entries(entries, mon_18 + timedelta(days=1), set()), [])
check("schedule: every day if no days", [e["say"] for e in due_entries(entries, datetime(2026, 12, 2, 9, 30), set())],
      ["stretch"])

with tempfile.TemporaryDirectory() as d:
    ex = Path(d) / "My Short" / "exports"
    ex.mkdir(parents=True)
    (ex / "old.mp4").write_bytes(b"x")
    w = ExportWatcher([f"{d}/*/exports"], settle=10, interval=0)
    f = ex / "retro_mac-v3.mp4"
    f.write_bytes(b"x" * 10)
    check("exports: new file not done yet", w.poll(100), [])
    f.write_bytes(b"x" * 20)                    # still rendering
    check("exports: still growing", w.poll(105), [])
    check("exports: stable but not long enough", w.poll(110), [])
    check("exports: done after settling (old file ignored)", w.poll(116), [f])
    check("exports: announced once", w.poll(130), [])
    check("exports: spoken name", spoken_name(f), "retro mac v3")

    tpl = Path(d) / "Short.prproj"
    tpl.write_text("template")
    path, created = create_project(f"{d}/Projects", "retro mac", ["footage", "exports"], str(tpl))
    check("project: creates folders + template copy", (created, path.name, sorted(os.listdir(path.parent))),
          (True, "Retro Mac.prproj", ["Retro Mac.prproj", "exports", "footage"]))
    check("project: existing one is not overwritten", create_project(f"{d}/Projects", "Retro Mac", [], "")[1], False)
    check("project: unsafe characters removed", create_project(f"{d}/Projects", "../x/y", [], "")[0].name, "X Y")

a = Assistant(load_config(), dry_run=True)
calls.clear()
a.mac._run = lambda *cmd, wait=True: calls.append(cmd)
a.state_path = Path(tempfile.mkdtemp()) / "state.json"
a.state = {}
a.free_gb = lambda: 5
a.check_disk()
a.check_disk()
check("disk: warns once when low", sum("Heads up" in c[-1] for c in calls if c[0] == "say"), 1)
b = Assistant(load_config(), dry_run=True)                 # "after a restart"
b.state = dict(a.state)
b.mac._run = lambda *cmd, wait=True: calls.append(cmd)
calls.clear()
b.free_gb = lambda: 5
b.check_disk()
check("disk: no repeat after a restart the same day", sum("Heads up" in c[-1] for c in calls if c[0] == "say"), 0)
b.free_gb = lambda: 100
b.check_disk()
check("disk: re-arms after space is freed", b.state.get("disk_warned_on"), "")
calls.clear()
b.free_gb = lambda: 0.4
b.check_disk()
b.free_gb = lambda: 30
b.check_disk()
check("disk: a short dip (one low reading) doesn't warn", sum("Heads up" in c[-1] for c in calls if c[0] == "say"), 0)
b.free_gb = lambda: 0.4
b.check_disk(); b.check_disk()
check("disk: says the number with its decimal", [c[-1] for c in calls if c[0] == "say"][-1:], ["Heads up: only 0.4 gigabytes free."])
for text, want in [("what is a lock screen", False), ("how long to boil an egg", False),
                   ("what is the nearest star to earth", False), ("lock the screen", "lock"), ("go to sleep", "sleep"),
                   ("how long to get home", "traffic"), ("what s the nearest pharmacy", "near"),
                   ("stop the timer", "reminders_clear")]:
    got = parse(text, PHRASES)
    check(f"question vs command: {text!r}", got.action if want else got.action in ("lock", "sleep", "traffic", "near"), want)

# ── voices ──
from mini.actions import Mac
m = Mac("Daniel", dry_run=False, rate=160, piper_model="/nonexistent/voice.onnx")
said = []
m._stoppable = lambda cmd: said.append(tuple(cmd))
m.say("hi")
check("broken Piper falls back to say (with rate)", said, [("say", "-v", "Daniel", "-r", "160", "hi")])

# ── AI (fake providers, no network) ──
import http.server

from mini import ai

check("parse 'ask ...'", parse("ask how many frames is three seconds", PHRASES).action, "ask")
check("unknown text is a fallback guess", parse("how tall is the eiffel tower", PHRASES).fallback, True)
check("explicit open is not a fallback", parse("open banana", PHRASES).fallback, False)

cfg = load_config()
cfg["features"]["ai"] = True
a = Assistant(cfg, dry_run=True)
for cmd, ok in [("pause the music", True), ("what time is it", True), ("chill mode", True),
                ("goodnight", False), ("close everything", False), ("exports", False),   # exports has `run`
                ("open banana", False), ("remind me in five minutes to stretch", True),
                ("remind me to stretch", False), ("rm -rf /", False), ("ask something", False)]:
    check(f"AI may run {cmd!r}: {ok}", a.ai_command_ok(cmd), ok)

said, ran = [], []
a.say = said.append
real_handle = a._handle
a._handle = lambda text, **kw: (ran.append(text), real_handle(text, **kw))[1]
for reply, want_said, want_ran in [
    ({"command": "pause the music", "answer": ""}, [], ["pause the music"]),
    ({"command": "goodnight", "answer": ""}, [cfg["assistant"]["not_understood"]], []),
    ({"command": "", "answer": "Seventy-two frames."}, ["Seventy-two frames."], []),
    (None, ["Sorry, I couldn't reach the AI."], []),
]:
    said.clear(); ran.clear()
    ai.ask = lambda c, s, t, *n, r=reply, **kw: r
    a.ask_ai("whatever")
    check(f"AI reply {reply} -> runs {want_ran}, says {want_said}", (ran, said), (want_ran, want_said))

said.clear()
asked = []
ai.ask = lambda c, s, t, **kw: asked.append(t) or {"command": "", "answer": "About 330 metres."}
real_handle("how tall is the eiffel tower")
check("not understood -> asks the AI", (asked, said), (["how tall is the eiffel tower"], ["About 330 metres."]))
cfg["features"]["ai"] = False
said.clear()
real_handle("how tall is the eiffel tower")
check("AI off -> can't find", said, ["I can't find how tall is the eiffel tower"])

# AI mode "always": the AI hears everything first, but commands still work without it.
cfg["features"]["ai"], cfg["ai"]["mode"] = True, "always"
for text, reply, want_asked, want_ran in [
    ("stop that racket", {"command": "pause the music", "answer": ""}, True, ["stop that racket", "pause the music"]),
    ("what time is it", None, True, ["what time is it"]),                 # no AI: handled offline
    ("what time is it", {"command": "", "answer": ""}, True, ["what time is it"]),   # AI made nothing of it
    ("goodnight", {"command": "", "answer": "nope"}, False, ["goodnight"]),          # never goes to the AI
]:
    said.clear(); ran.clear(); asked.clear()
    ai.ask = lambda c, s, t, *n, r=reply, **kw: asked.append(t) or r
    a.handle(text)
    check(f"AI always: {text!r} (AI says {reply}) -> asked {want_asked}, ran {want_ran}",
          (bool(asked), ran, len(asked)), (want_asked, want_ran, int(want_asked)))
said.clear()
ai.ask = lambda c, s, t, **kw: None
a.handle("what time is it")
check("AI always, no AI: 'what time is it' answered offline", said[0].startswith("It is"), True)
cfg["ai"]["mode"] = "fallback"

# The AI may ask one question back; voice then listens for the answer, with the context.
replies = iter([{"command": "", "answer": "Which mode do you mean?"}, {"command": "chill mode", "answer": ""}])
asked.clear(); said.clear(); ran.clear()
ai.ask = lambda c, s, t, **kw: asked.append(t) or next(replies)
a.q = __import__("queue").Queue()
answers = iter(["the relaxed one", ""])                     # then silence
a.hear = lambda audio, *_, **__: next(answers)
a.handle_and_follow_up("let's go into too much")
check("AI asks back -> it listens and sends the answer with context",
      ("Which mode do you mean?" in asked[1] and asked[1].endswith("the relaxed one")), True)
check("...and then runs what the AI picked", ran[-1], "chill mode")
check("...and stops listening after that", a.ai_question, None)
for text in ["let's go into chill mode", "switch to work mode", "turn on edit mode", "start stream mode"]:
    check(f"mode said naturally: {text!r}", parse(text, a.phrases).action, "custom")

# ── conversation ("let's talk"): small history, short prompt, same safety ──
from mini import main as hb
calls = []
def fake_ask(reply):
    return lambda c, s, msgs, max_tokens=300, **kw: calls.append((s, [dict(m) for m in msgs] if isinstance(msgs, list) else msgs, max_tokens)) or reply
for text in ["let's talk", "lets chat", "talk to me", "conversation mode"]:
    check(f"parse {text!r} -> talk", parse(text, a.phrases).action, "talk")
for text in ["that's all", "bye", "goodbye", "stop talking"]:
    check(f"parse {text!r} -> cancel", parse(text, a.phrases).action, "cancel")
cfg["features"]["ai"] = False
said.clear()
a.handle("let's talk")
check("talk with AI off -> says it needs the AI", (a.talk, "needs the AI" in said[0]), (None, True))
cfg["features"]["ai"] = True
a.handle("let's talk")
check("let's talk -> conversation starts", a.talk is not None, True)
calls.clear(); said.clear()
ai.ask = fake_ask({"command": "", "answer": "A prime lens has one focal length."})
a.handle("what is a prime lens")
system, msgs, max_tokens = calls[0]
check("talk: short prompt, no app or menu list", ("Apps:" in system, "Commands:" in system, len(system) < 800), (False, False, True))
check("talk: history and a token cap are sent", (msgs, max_tokens), ([{"role": "user", "content": "what is a prime lens"}], hb.ANSWER_LENGTH["normal"][2]))
check("talk: answer spoken", said, ["A prime lens has one focal length."])
a.handle("and a zoom lens")
check("talk: the next turn carries the history", [m["role"] for m in calls[1][1]], ["user", "assistant", "user"])
calls.clear()
a.handle("what time is it")
check("talk: a real command runs locally, no tokens", (calls, a.talk is not None), ([], True))
for i in range(10):                                   # long turns: trimmed, older ones folded into a summary
    a.handle(f"tell me something long number {i} " + "blah " * 60)
h = a.talk["history"]
check("talk: history trimmed by count and characters",
      (len(h) <= hb.TALK_KEEP, sum(len(m["content"]) for m in h) <= hb.TALK_CHARS, h[0]["role"]), (True, True, "user"))
check("talk: older turns become a short summary", 0 < len(a.talk["summary"]) <= hb.TALK_SUMMARY, True)
check("talk: summary goes in the prompt", a.talk["summary"][-20:] in a.talk_prompt(), True)
check("talk: never written to disk", any(e.get("talk") for e in a.state["recent"]), False)
ran.clear()
ai.ask = fake_ask({"command": "pause the music", "answer": ""})
a.handle("could you shush the tunes")
check("talk: AI command that passes ai_command_ok runs", ran[-1], "pause the music")
ran.clear(); calls.clear()
ai.ask = fake_ask({"command": "goodnight", "answer": ""})
a.handle("turn everything off for the night")
check("talk: AI can't run goodnight (asks once with the full list, still refused)",
      (ran, len(calls), "Apps:" in calls[1][0]), (["turn everything off for the night"], 2, True))
for end in ["thanks", "that's all", "stop", "goodbye"]:
    a.handle("let's talk")
    a.handle(end)
    check(f"talk: {end!r} ends it and clears the history", a.talk, None)
a.handle("let's talk")
a.talk["last"] -= hb.TALK_IDLE + 1
check("talk: forgotten after 2 minutes idle", a.talking(), False)
heard = iter(["what is a gimbal", "and is it heavy", ""])   # then silence
a.hear = lambda audio, *_, **__: next(heard)
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "It steadies the camera."})
a.handle_and_follow_up("let's talk")
check("talk: listens without the wake word until silence", (len(calls), a.talk), (2, None))
asked_how = []
heard = iter(["is it heavy", ""])
a.hear = lambda audio, seconds=0, commands_only=False: asked_how.append(commands_only) or next(heard)
calls.clear()
a.handle_and_follow_up("what is a gimbal")
check("follow-up: after an AI answer a question goes to the AI too, with the answer as context",
      (asked_how, len(calls), "you answered" in calls[-1][1]), ([False, False], 2, True))
waits = []
a.hear = lambda audio, seconds=0, commands_only=False: waits.append(seconds) or ""
a.cfg["listen"].update(answer_seconds=15, more_seconds=3)
a.handle_and_follow_up("what is a gimbal")
check("follow-up: [listen] answer_seconds after an answer", waits, [15])
waits.clear(); a.cfg["listen"]["answer_seconds"] = 0
a.handle_and_follow_up("what is a gimbal")
check("follow-up: answer_seconds = 0 doesn't listen after an answer", waits, [])
a.cfg["listen"].update(answer_seconds=8, more_seconds=5)
for length, told, cap in [("short", "one short sentence", 200), ("detailed", "up to five sentences", 600)]:
    a.cfg["ai"]["answer_length"] = length
    calls.clear()
    a.handle("what is a gimbal")
    check(f"answer length {length}: told and capped", (told in calls[-1][0], calls[-1][2]), (True, cap))
a.cfg["ai"].pop("answer_length")
a.hear = lambda audio, seconds=0, commands_only=False: asked_how.append(commands_only) or next(heard)
heard = iter(["yes please", ""])
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "I can open the News app if you'd like."})
a.handle_and_follow_up("what's new in films")
check("follow-up: 'yes please' to an AI offer goes back to the AI, with its offer",
      (len(calls), "News app" in calls[-1][1]), (2, True))
heard = iter(["yeah", ""])
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "The Eiffel Tower is about 330 metres tall."})
a.handle_and_follow_up("how tall is the eiffel tower")
check("follow-up: a stray 'yeah' after a plain answer (no offer) stays here", len(calls), 1)
heard = iter(["yes", ""])
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "Want me to open the News app?"})
a.handle_and_follow_up("what's new in films")
check("follow-up: 'yes' to an AI offer asked as a question goes back to the AI",
      (len(calls), "News app" in calls[-1][1]), (2, True))
check("offer: what counts as an offer",
      [bool(hb.OFFER.search(s)) for s in ["I can open it if you'd like.", "Shall I set a timer?", "Want me to play it?",
                               "Would you like me to read it?", "It's 330 metres tall.", "I can't tell."]],
      [True, True, True, True, False, False])
ai.ask = lambda c, s, t, **kw: None
a.handle("let's talk"); said.clear()
a.handle("why is the sky blue")
check("talk: no AI reachable -> says so and ends", (said, a.talk), (["Sorry, I couldn't reach the AI, so I can't talk right now."], None))

# ── control inside apps: menus of the app in front, Apple Shortcuts ──
from mini import menus, settings
ITEMS = [["Premiere Pro", "Settings…", "Export..."], ["File", "Save"], ["File", "Export", "Media…"],
         ["File", "Export", "Captions…"], ["File", "Export", "Quick Export as PNG"], ["Edit", "Delete"], ["Edit", "Select All"],
         ["Clip", "Speed/Duration…"], ["File", "Close Project"]]
real_front = menus.front_menus
menus.front_menus = lambda max_age=5, ask=False: ("Premiere Pro", ITEMS)
clicked, shortcuts_ran = [], []
a.click_menu = clicked.append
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
check("AI may click a menu item that exists", a.ai_command_ok("click file > export > media…"), True)
check("AI may not click one that doesn't", a.ai_command_ok("click file > format hard drive"), False)
said.clear(); clicked.clear()
a.handle_unlocked("click edit > delete")
check("AI's risky pick still asks first", (said, clicked), (["Delete, in Premiere Pro? Say yes to confirm."], []))
a.pending_confirm = None
check("AI gets the front app's menus", "Premiere Pro" in a.ai_prompt() and "File > Export > Media…" in a.ai_prompt(), True)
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
check("AI may run a shortcut that exists", (a.ai_command_ok("run shortcut add artwork"), a.ai_command_ok("run shortcut nope")), (True, False))
check("modes can run shortcuts",
      settings.check_commands({"x": {"say": "", "open": [], "phrases": [], "shortcuts": ["Add Artwork"]}}, {}, lambda n: True,
                              lambda n: n in a.shortcuts)["x"]["shortcuts"], ["Add Artwork"])
try:
    settings.check_commands({"x": {"shortcuts": ["Nope"]}}, {}, lambda n: True, lambda n: False)
    check("modes refuse unknown shortcuts", "accepted", "refused")
except ValueError:
    check("modes refuse unknown shortcuts", "refused", "refused")
menus.front_menus = real_front
for tts, voice in [("say", "Not A Voice"), ("espeak", ""), ("say", "Daniel; rm -rf ~")]:
    try:
        a.preview(tts, voice)
        check(f"voice preview refuses {tts!r} {voice!r}", "played", "refused")
    except ValueError:
        check(f"voice preview refuses {tts!r} {voice!r}", "refused", "refused")

importlib_ai = __import__("importlib").reload(ai)          # undo the fakes above
got = []


class FakeAPI(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append((self.path, self.headers["Authorization"],
                    json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        content = '{"command": "", "answer": "hi"}'
        sent = got[-1][2]
        if sent.get("stream"):                     # streamed: the answer in small pieces
            pieces = ['{"command": "", ', '"answer": "The latest is', ' V4. It came', ' out in May."}']
            self.send_response(200)
            self.end_headers()
            for piece in pieces:
                if self.path == "/api/chat":
                    self.wfile.write(json.dumps({"message": {"content": piece}, "done": False}).encode() + b"\n")
                else:
                    self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}).encode() + b"\n\n")
            if self.path == "/api/chat":
                self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "prompt_eval_count": 50, "eval_count": 12}).encode() + b"\n")
            else:
                self.wfile.write(b'data: {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 12}}\n\ndata: [DONE]\n\n')
            return
        body = json.dumps({"message": {"content": content}} if self.path == "/api/chat"     # Ollama
                          else {"choices": [{"message": {"content": content}}],
                                "usage": {"prompt_tokens": 120, "completion_tokens": 9}}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeAPI)
threading = __import__("threading")
threading.Thread(target=api.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{api.server_address[1]}"
ai.api_key = lambda p: {"deepseek": "sk-test"}.get(p, "")      # claude/openai: no key -> skipped
reply = ai.ask({"providers": ["claude", "openai", "deepseek"], "deepseek": {"model": "deepseek-chat", "url": url}},
               "system", "hello")
check("AI: skips providers without a key, uses the next", reply, {"command": "", "answer": "hi"})
check("AI: OpenAI-style request (path, key, JSON mode, model)",
      (got[0][0], got[0][1], got[0][2]["response_format"], got[0][2]["model"]),
      ("/chat/completions", "Bearer sk-test", {"type": "json_object"}, "deepseek-chat"))
check("AI: nothing configured -> None", ai.ask({"providers": ["openai"]}, "s", "t"), None)
got.clear()
reply = ai.ask({"providers": ["ollama"], "ollama": {"model": "llama3.2:3b", "url": url}}, "system", "hello")
check("AI: Ollama, no key needed", reply, {"command": "", "answer": "hi"})
check("AI: Ollama request (path, no key, schema, model, not streamed)",
      (got[0][0], got[0][1], got[0][2]["format"]["required"], got[0][2]["model"], got[0][2]["stream"]),
      ("/api/chat", None, ["command", "answer"], "llama3.2:3b", False))
CHAT = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello."}, {"role": "user", "content": "how are you"}]
for name, pc in [("ollama", {"model": "llama3.2:3b", "url": url}), ("deepseek", {"model": "deepseek-chat", "url": url})]:
    got.clear()
    ai.ask({"providers": [name], name: pc}, "system", CHAT, 150)
    body = got[0][2]
    check(f"AI: {name} gets the conversation history and the token cap",
          (body["messages"][1:], body.get("max_tokens", body.get("options", {}).get("num_predict"))), (CHAT, 150))
closed = socket.socket(); closed.bind(("127.0.0.1", 0)); dead = f"http://127.0.0.1:{closed.getsockname()[1]}"; closed.close()
reply = ai.ask({"providers": ["ollama", "deepseek"], "ollama": {"url": dead},
                "deepseek": {"model": "deepseek-chat", "url": url}}, "system", "hello")
check("AI: Ollama not running -> the next provider", reply, {"command": "", "answer": "hi"})
check("AI: Ollama running? (fake server has no /api/tags; closed port)", (ai.ollama_running(url), ai.ollama_running(dead)), (False, False))
for name, pc in [("deepseek", {"model": "deepseek-chat", "url": url}), ("ollama", {"model": "llama3.2:3b", "url": url})]:
    feed, used = ai.AnswerFeed(), []
    reply = ai.ask({"providers": [name], name: pc}, "system", "hello", on_answer=feed.update,
                   on_usage=lambda *u: used.append(u))
    feed.close()
    check(f"AI: {name} streams the answer sentence by sentence",
          (list(feed.sentences()), reply["answer"], used), (["The latest is V4.", "It came out in May."],
                                                            "The latest is V4. It came out in May.", [(name, 50, 12)]))
api.shutdown()
ai.ask = lambda *args, **kw: None    # from here on no real AI: tests below must never reach the internet

check("AI: answer so far, once the command is known to be empty",
      [ai.partial_answer(t) for t in ['{"command": "', '{"command": "pause", "answer": "x',
                                      '{"command": "", "answer": "Hi. It\\u00', '{"command": "", "answer": "say \\"hi\\"']],
      [None, None, "Hi. It", 'say "hi"'])

# ── settings from the panel ──
import tomllib

from mini import settings

def refused(changes, rules=settings.EDITABLE):
    try:
        settings.check(changes, rules)
        return False
    except ValueError:
        return True

check("settings: AI order and model can be changed",
      settings.check({"ai": {"providers": ["claude", "deepseek"], "deepseek": {"model": "deepseek-flash"}}}),
      {"ai": {"providers": ["claude", "deepseek"], "deepseek": {"model": "deepseek-flash"}}})
for bad, why in [({"http": {"token": "x"}}, "the HTTP token"), ({"http": {"host": "0.0.0.0"}}, "the HTTP host"),
                 ({"features": {"ai": "yes"}}, "a non-boolean switch"), ({"ai": {"providers": ["evil"]}}, "an unknown provider"),
                 ({"assistant": {"rate": 9999}}, "a silly speed"), ({"assistant": {"name": "a\nb"}}, "multi-line text"),
                 ({"assistant": {"tts": "espeak"}}, "an unknown voice engine"), ({"listen": {"model_path": "/etc"}}, "the model path")]:
    check(f"settings: refuses {why}", refused(bad), True)

apps = AppIndex(["Spotify", "Brave Browser", "Adobe Premiere Pro 2026"]).resolve
modes = settings.check_commands({"chill": {"say": "Relax.", "open": ["Spotify", "Adobe Premiere Pro"], "phrases": ["chill out"]},
                                 "exports": {"say": "Here.", "open": [], "phrases": []}},
                                {"exports": {"run": "open ~/Movies"}}, apps)
check("modes: saved (fuzzy app names ok), and an existing `run` is kept", (modes["chill"]["open"], modes["exports"]["run"]),
      (["Spotify", "Adobe Premiere Pro"], "open ~/Movies"))
for bad, why in [({"x": {"run": "rm -rf ~"}}, "setting `run`"), ({"Bad Name!": {}}, "an unsayable name"),
                 ({"chill": {"open": ["Not An App"]}}, "an app that isn't installed")]:
    try:
        settings.check_commands(bad, {}, apps)
        check(f"modes: refuses {why}", False, True)
    except ValueError:
        check(f"modes: refuses {why}", True, True)

with tempfile.TemporaryDirectory() as d:
    local = Path(d) / "config.local.toml"
    local.write_text('[features]\nai = true\n\n[commands.old]\nsay = "bye"\n')
    settings.save_local(local, {"assistant": {"owner": 'Nat "N"'}, "commands": {"chill": {"say": "Hi", "open": []}}})
    back = tomllib.loads(local.read_text())
    check("save: merges, keeps other settings, writes valid TOML",
          (back["features"]["ai"], back["assistant"]["owner"]), (True, 'Nat "N"'))
    check("save: modes are replaced as a whole (deleted stays deleted)", list(back["commands"]), ["chill"])

a = Assistant(load_config(), dry_run=True)
a.restart = lambda: None
ai.api_key = lambda p: "sk-supersecret123" if p == "deepseek" else ""
shown = json.dumps(a.settings())
check("settings: says a key is saved, never shows it", ("sk-supersecret" in shown, a.settings()["keys"]["deepseek"]),
      (False, True))
srv = server.start(a, port=0)
port = srv.server_address[1]
check("http: GET /settings", get(port, "/settings")[0], 200)
check("http: forbidden setting -> 400 with a message",
      post(port, json.dumps({"settings": {"http": {"token": ""}}}).encode(), JSON), (400, None))
a.reminders = ReminderStore(Path(tempfile.mkdtemp()) / "r.json")
a.reminders.add(Reminder("abc", 9e12, "stretch"))
req = urllib.request.Request(f"http://127.0.0.1:{port}/reminders/delete", data=b'{"id": "abc"}', headers=JSON)
check("http: delete one reminder", (json.load(urllib.request.urlopen(req))["deleted"], a.reminders.items), (True, []))
req = urllib.request.Request(f"http://127.0.0.1:{port}/key", headers=JSON,
                             data=json.dumps({"provider": "deepseek", "key": 'sk-abc" ; rm -rf ~'}).encode())
try:
    urllib.request.urlopen(req)
    check("keys: refuses something that isn't a key (quotes, spaces)", 200, 400)
except urllib.error.HTTPError as e:
    check("keys: refuses something that isn't a key (quotes, spaces)", e.code, 400)
srv.shutdown()

# ── activity survives a restart ──
import mini.main as hm
fresh_cfg, old_root = load_config(), hm.ROOT
with tempfile.TemporaryDirectory() as d:
    hm.ROOT = Path(d)                                         # state.json and reminders go here
    try:
        Assistant.save_state = _real_save_state                 # this test needs the real file (in a temp dir)
        first = Assistant(fresh_cfg, dry_run=True)
        first.handle("what time is it")
        first.handle("mute")
        check("activity chart survives a restart", sum(Assistant(fresh_cfg, dry_run=True).activity), 2)
        from datetime import timedelta
        later = Assistant(fresh_cfg, dry_run=True)
        later.activity_day -= timedelta(days=1)                 # as if those 2 were yesterday
        check("after midnight the chart still shows the last 24 hours", sum(later.last_24h()) <= 2, True)
        today, prev = later.days(datetime.now())
        check("after midnight: yesterday kept, today starts at 0", (sum(today), sum(prev)), (0, 2))
    finally:
        hm.ROOT = old_root
        Assistant.save_state = lambda self, **changes: self.state.update(changes)

# ── traffic and places (Apple Maps faked: no network) ──
from mini import maps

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
      (m.suggest_places("damrak 1", "Schiphol"), typed), (["Damrak 1, Amsterdam, Netherlands"], [("damrak 1", "Schiphol")]))
check("places: no lookup for 1-2 letters", m.suggest_places("da"), [])
check("places: long input is cut off", typed.clear() or (m.suggest_places("x" * 500), len(typed[0][0]))[1], 100)
def fail(*_):
    raise RuntimeError("Apple Maps didn't answer")
maps.eta = fail
maps.suggest = fail
check("places: Apple Maps down -> no suggestions, no crash", m.suggest_places("damrak 1"), [])
said.clear()
m.handle("how long to work")
check("maps: says what went wrong", said, ["I couldn't check the traffic: Apple Maps didn't answer."])
check("settings: your own answers after the wake word",
      settings.check({"assistant": {"replies": ["Yes, {owner}?", " ", "Hm?"]}}), {"assistant": {"replies": ["Yes, {owner}?", "Hm?"]}})
for bad in [{"replies": []}, {"replies": "Yes?"}, {"replies": ["x" * 81]}, {"kokoro_voice": "../../etc"}, {"tts": "say"}]:
    try:
        settings.check({"assistant": bad})
        check(f"settings refuse {bad}", "accepted", "refused")
    except ValueError:
        check(f"settings refuse {str(bad)[:40]}", "refused", "refused")
check("settings: a Kokoro voice", settings.check({"assistant": {"tts": "kokoro", "kokoro_voice": "bm_george"}}),
      {"assistant": {"tts": "kokoro", "kokoro_voice": "bm_george"}})
ok = {"wake": {"min_confidence": 0.97}, "clap": {"threshold": 0.2}, "quiet": {"from": "23:00", "to": "8:00"},
      "listen": {"cut_in": False, "push_to_talk": "Control+Option+Space", "answer_seconds": 15},
      "ai": {"answer_length": "short"}}
check("settings: sensitivity, quiet hours, push to talk, answer length", settings.check(ok),
      {**ok, "listen": {**ok["listen"], "push_to_talk": "control+option+space"}})
check("settings: empty quiet hours and push to talk = off",
      settings.check({"quiet": {"from": "", "to": ""}, "listen": {"push_to_talk": ""}}),
      {"quiet": {"from": "", "to": ""}, "listen": {"push_to_talk": ""}})
for bad in [{"wake": {"min_confidence": 0.1}}, {"wake": {"min_confidence": True}}, {"clap": {"threshold": "0.3"}},
            {"quiet": {"from": "25:00"}}, {"quiet": {"to": "8pm"}}, {"listen": {"push_to_talk": "m"}},
            {"listen": {"push_to_talk": "option+m; rm"}}, {"ai": {"answer_length": "huge"}}]:
    check(f"settings refuse {bad}", refused(bad), True)
check("settings: wake phrase must be 1-4 plain words",
      [refused({"wake": {"phrase": p}}) for p in ["hey mini", "  ", "", "a", "hey mini please wake up now", "hey <mini>"]],
      [False, True, True, True, True, True])
w = Assistant({**load_config(), "wake": {**load_config()["wake"], "phrase": "  "}}, dry_run=True)
check("an empty wake phrase in the config falls back to 'hey mini'", w.wake_phrase, "hey mini")
from datetime import datetime as _dt
q = Assistant(cfg, dry_run=True)
q.cfg = {**cfg, "quiet": {"from": "23:00", "to": "08:00"}}
check("quiet hours span midnight", [q.quiet_now(_dt(2026, 1, 1, h)) for h in (22, 23, 3, 8)], [False, True, True, False])
q.cfg = {**cfg, "quiet": {"from": "", "to": "08:00"}}
check("quiet hours: off when one is empty", q.quiet_now(_dt(2026, 1, 1, 3)), False)
q.cfg = {**cfg, "quiet": {"from": "00:00", "to": "23:59"}}
q_said, q_notes = [], []
q.say, q.mac.notify = q_said.append, lambda t, m: q_notes.append(t)
q.mac.wake_display = lambda: q_said.append("woke")
q.ring("Reminder", "stretch", "Reminder: stretch")
check("quiet hours: a reminder is a notification only", (q_said, q_notes), ([], ["Reminder"]))
with tempfile.TemporaryDirectory() as d:
    q.reminders = ReminderStore(Path(d) / "reminders.json")
    q.reminders.add(Reminder("r1", 100, "first")); q.reminders.add(Reminder("r2", 100, "second"))
    rang = []
    def flaky_ring(title, message, spoken, sound=True):
        rang.append(message)
        if message == "first":
            raise OSError("no audio device")
    q.ring = flaky_ring
    q.next_disk_check = q.next_call_check = 9e12
    try:
        q.background_tick(None, set())
    except OSError:
        pass
    check("reminders: one failing to ring doesn't lose the other", [r.id for r in q.reminders.items], ["r2"])
    q.background_tick(None, set())
    check("reminders: the other rings next, then is gone", (rang, q.reminders.items), (["first", "second"], []))

# Kokoro failing falls back to Piper, then the macOS voice: it always says something.
class Broken:
    voice, speed = "af_heart", 1.0
    def speak(self, *args): raise RuntimeError("model gone")
spoken = []
km = Mac("Daniel", dry_run=False, kokoro=Broken())
km._stoppable = lambda cmd: spoken.append(tuple(cmd))
km.say("hello")
check("voice: Kokoro broken -> still speaks (backup)", spoken[0][:3], ("say", "-v", "Daniel"))
from mini import kokoro
KDIR = Path(__file__).resolve().parent.parent / "models/kokoro"
if kokoro.installed(KDIR):                              # the realistic voice runs in its own process
    import os as _os, tempfile as _tf, time
    kv = kokoro.KokoroVoice(KDIR, keep_seconds=2)
    wav_out = Path(_tf.mkdtemp()) / "k.wav"
    kv.wav("Yes?", wav_out)
    check("kokoro: makes speech in a worker process", wav_out.stat().st_size > 1000 and kv._worker.pid != _os.getpid(), True)
    time.sleep(3)
    check("kokoro: the worker quits when idle (all its memory back)", kv._worker.poll() is not None, True)
# ── several commands in one sentence ──
for text, want in [("what's the weather and close photoshop", ["what's the weather", "close photoshop"]),
                   ("close photoshop and spotify", ["close photoshop", "close spotify"]),
                   ("volume up, then next song", ["volume up", "next song"]),
                   ("remind me to buy milk and eggs", ["remind me to buy milk and eggs"]),
                   ("what's the difference between rain and snow", ["what's the difference between rain and snow"])]:
    check(f"several commands: {text!r}", m.split_commands(text), want)

# ── weather (Open-Meteo faked) ──
from mini import weather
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

# ── the AI only gets what fits (tokens) ──
small, big = m.ai_prompt("how are you"), m.ai_prompt("")
check("AI prompt: small talk sends no app list", "Adobe" not in small.split("Apps:")[1].split("\n")[0], True)
check(f"AI prompt: {len(small)} chars for small talk, under 2000", len(small) < 2000, True)

# ── bug-hunt fixes ──
toml_text = settings.dumps({"assistant": {"name": "Mi\tni", "greeting": "line\u0001 \"quoted\" back\\slash"}})
check("settings: tabs and control characters still give valid TOML",
      tomllib.loads(toml_text)["assistant"], {"name": "Mi\tni", "greeting": "line\u0001 \"quoted\" back\\slash"})
from mini import schedule as sched_mod
from mini.exports import ExportWatcher
fired_test: set = set()
check("schedule: a bad 'at' is skipped, not a crash",
      sched_mod.due_entries([{"at": "6pm", "say": "x"}, {"at": "18:00", "say": "y"}],
                            datetime(2026, 12, 1, 18, 0), fired_test), [{"at": "18:00", "say": "y"}])
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "not-a-folder.mp4").write_text("x")
    check("exports: a pattern that matches a file doesn't crash", ExportWatcher([f"{d}/*"]).poll(1e12), [])
saved_errors = []
m2 = Assistant(load_config(), dry_run=True)
m2.state_path = Path(tempfile.mkdtemp()) / "state.json"
def saver(n):
    try:
        for i in range(40):
            _real_save_state(m2, **{f"k{n}": i})
    except Exception as e:
        saved_errors.append(e)
threads = [__import__("threading").Thread(target=saver, args=(n,)) for n in range(6)]
[t.start() for t in threads]; [t.join() for t in threads]
check("state.json: 6 threads saving at once, no errors and valid JSON",
      (saved_errors, [json.loads(m2.state_path.read_text())[f"k{n}"] for n in range(6)]), ([], [39] * 6))
m2.say = said_m2 = []
m2.say = lambda text: said_m2.append(text)
m2.handle("yes")
check("a 'yes' with nothing to confirm stays quiet", said_m2, [])
check("settings: home and work can be set", settings.check({"places": {"home": "Damrak 1"}}), {"places": {"home": "Damrak 1"}})

# ── modes put each app on its screen ──
from mini import helpers
modes = settings.check_commands({"edit": {"open": ["Spotify", "Adobe Premiere Pro"], "screens": {"Spotify": 2, "Adobe Premiere Pro": 1}}},
                                {}, apps)
check("screens: saved per app", modes["edit"]["screens"], {"Spotify": 2, "Adobe Premiere Pro": 1})
check("screens: none set -> not written", "screens" in settings.check_commands({"x": {"open": ["Spotify"], "screens": {}}}, {}, apps)["x"], False)
for bad, why in [({"Spotify": 7}, "screen 7"), ({"Spotify": 0}, "screen 0"), ({"Spotify": "2"}, "a text number"),
                 ({"Spotify": True}, "on/off"), ({"Brave Browser": 1}, "an app the mode doesn't open"), (["Spotify"], "a list")]:
    try:
        settings.check_commands({"x": {"open": ["Spotify"], "screens": bad}}, {}, apps)
        check(f"screens: refuses {why}", False, True)
    except ValueError:
        check(f"screens: refuses {why}", True, True)
with tempfile.TemporaryDirectory() as d:
    local = Path(d) / "config.local.toml"
    settings.save_local(local, {"commands": modes})
    check("screens: survive saving to config.local.toml", tomllib.loads(local.read_text())["commands"]["edit"]["screens"],
          {"Spotify": 2, "Adobe Premiere Pro": 1})

cfg = load_config()
cfg["commands"] = {"edit": {"say": "", "open": ["Spotify", "Brave"], "screens": {"Spotify": 2}}}
a = Assistant(cfg, dry_run=True)
a.apps = AppIndex(["Spotify", "Brave Browser"])
done = []
a.mac.open_app = lambda app: done.append(("open", app))
a.mac.place_windows = lambda screens: done.append(("place", screens))
a.handle("edit mode")
check("screens: opens every app first, then moves windows (real app names)", done,
      [("open", "Spotify"), ("open", "Brave Browser"), ("place", {"Spotify": 2})])

calls, said = [], []
real_run = helpers.run
helpers.run = lambda name, *args, **kw: calls.append((name, *args)) or {"screens": 1, "moved": [], "skipped": ["Spotify"]}
wm = Mac("Daniel", dry_run=False)
wm.say = said.append
wm._place({"Spotify": 2, "Adobe Photoshop 2026": 1})
check("screens: asks the helper to move each app", calls, [("windows", "move", "Spotify", "2", "Adobe Photoshop 2026", "1")])
def no_helper(*_, **__):
    raise RuntimeError("the windows helper couldn't be built")
helpers.run = no_helper
wm._place({"Spotify": 2})
check("screens: one display, or no helper -> nothing said, no crash", said, [])
helpers.run = lambda name, *args, **kw: {"screens": 2, "apps": {"Spotify": 2}}
a.mac.dry_run = False
check("screens: 'where are they now' uses the mode's names", a.window_screens(["spotify", "Brave"]),
      {"screens": 2, "apps": {"spotify": 2}})
helpers.run = real_run

# ── calls: the wake word rests while a call app uses the mic ──
b = Assistant(load_config(), dry_run=True)
b.q = object()
helpers.run = lambda name, *args, **kw: {"call": True, "app": "Zoom"} if name == "calls" else {}
b.check_call()
check("call: one reading isn't a call yet (an app can grab the mic for a moment)", b.in_call, "")
b.check_call()
check("call: noticed on the second reading, shown in status", (b.in_call, b.status()["call"]), ("Zoom", "Zoom"))
b.ignore_call()
b.check_call(); b.check_call()
check("call: 'not in a call' keeps the wake word on while that app holds the mic", b.in_call, "")
helpers.run = lambda name, *args, **kw: {"call": False, "app": ""}
b.check_call()
check("call: hung up", b.in_call, "")
helpers.run = lambda name, *args, **kw: {"call": True, "app": "Zoom"}
b.check_call(); b.check_call()
check("call: after the app let go of the mic, a new call counts again", b.in_call, "Zoom")
helpers.run = lambda name, *args, **kw: {"call": False, "app": ""}
b.check_call()
check("call: hung up at once", b.in_call, "")
def broken(*args, **kw):
    raise RuntimeError("the calls helper couldn't be built")
helpers.run = broken
b.check_call()
check("call: no helper -> no crash, retried later", (b.in_call, b.next_call_check > time.time() + 60), ("", True))
b.cfg["wake"]["pause_in_calls"] = False
check("call: setting off -> not watched", b.watch_calls(), False)
helpers.run = real_run

# ── usage: tokens per provider, maps and weather per day, 30 days, estimated cost ──
b.state = {"usage": {f"2026-10-{d:02d}": {"weather": 1} for d in range(1, 32)}}
b.cfg["ai"]["prices"] = {"deepseek": [1.0, 2.0]}
b.count_ai("deepseek", 1000, 500)
b.count_ai("deepseek", 1000, 500)
b.count("maps")
u = b.usage()
today = u["days"][0]
check("usage: today's tokens, maps and cost", (today["ai"], today["maps"], today["cost"]), ({"deepseek": [2000, 1000]}, 1, 0.004))
check("usage: keeps 30 days", len(u["days"]), 30)
check("usage: in /status", "usage" in b.status(), True)

# ── "what can you do?" and the Commands page ──
said.clear()
b.say = said.append
b.handle("what can you do")
check("help: says what it can, briefly", (said[0].startswith("I can open and close apps"), len(said[0].split()) < 60), (True, True))
lst = b.command_list()
check("commands page: modes first, every feature listed",
      (lst[0]["label"], {"weather", "apps", "ai"} <= {f["feature"] for f in lst}), ("Your modes", True))
check("commands page: every example is a real command",
      [e for f in lst if f["feature"] not in ("", "menus", "shortcuts", "ai") for e in f["examples"]
       if parse(e, b.phrases).fallback], [])
check("settings: feature labels come from Mini", b.settings()["labels"]["weather"][0], "Weather")

# ── skills: each file's phrases and examples land on that skill, and it has everything it needs ──
from mini import skills, settings
for s in skills.SKILLS:
    name = s.__name__.rsplit(".", 1)[1]
    check(f"skill {name}: phrases and examples parse to it",
          [p for p in s.PHRASES + s.HELP[3] if parse(p, b.phrases).action not in s.ACTIONS], [])
    check(f"skill {name}: has a switch, help, AI line and handler",
          (s.FEATURE in settings.FEATURES, len(s.HELP), bool(s.AI), callable(s.handle)), (True, 4, True, True))
said.clear()
b.handle("what's the time")
check("skill handler runs through handle()", said[-1].startswith("It is "), True)

# ── "undo that" ──
c = Assistant(load_config(), dry_run=True)
done, said = [], []
c.say = said.append
c.mac.running_apps = lambda: ["Finder", "Spotify"]
c.mac.open_app = lambda app: done.append(("open", app))
c.mac.quit_apps = lambda apps: done.append(("quit", *apps))
c.mac.quit_app = lambda app: done.append(("quit", app))
c.mac.volume = lambda how: done.append(("volume", how))
c.mac.volume_settings = lambda: (40, False)
c.mac.set_volume = lambda level, muted: done.append(("set volume", level, muted))
check("undo: nothing yet", (c.handle("undo that").action, said[-1]), ("undo", "There's nothing I can undo."))
check("plain 'undo' is still the app's menu item", parse("undo", c.phrases).action, "menu")
app = c.apps.resolve("photoshop")
c.handle("open photoshop")
c.handle("undo that")
check("undo: closes an app Mini opened", done[-1], ("quit", app))
c.handle("close spotify")
c.handle("undo that")
check("undo: reopens an app Mini closed", done[-1], ("open", c.apps.resolve("spotify")))
c.handle("mute")
c.handle("take that back")
check("undo: restores the volume and mute", done[-1], ("set volume", 40, False))
c.handle("open finder")                       # already running: nothing to undo
check("undo: an app that was already open stays open", c.undo_list, [])
done.clear()
c.handle("work mode")
opened = [x for x in done if x[0] == "open"]
c.handle("undo that")
check("undo: a mode's apps are closed again", done[-1][1:], tuple(a for _, a in opened if a not in ("Finder", "Spotify")))
check("undo: status says when there's something to undo", c.status()["undo"], False)

# ── smooth talking: streamed answers, cutting in, timing ──
from types import SimpleNamespace
from mini.voice import Voice
st = Assistant(load_config(), dry_run=True)
st.cfg.setdefault("ai", {})["providers"] = ["deepseek"]
st.cfg.setdefault("features", {})["ai"] = True
spoken = []
st.mac.say = lambda text: spoken.extend([text] if isinstance(text, str) else list(text))
def streaming_ask(cfg, system, text, max_tokens=300, on_usage=None, on_answer=None):
    for so_far in ["Paris is", "Paris is the capital. It has", "Paris is the capital. It has two million people."]:
        on_answer(so_far)
    return {"command": "", "answer": "Paris is the capital. It has two million people."}
ai.ask = streaming_ask
st.ask_ai("what is the capital of france")
check("streamed answer: spoken once, sentence by sentence", spoken, ["Paris is the capital.", "It has two million people."])
ai.ask = lambda *args, **kw: None

fake = SimpleNamespace(wake_phrase="hey mini", min_conf=0.9)
res = lambda *ws, conf=1.0: {"result": [{"word": w, "conf": conf} for w in ws]}
check("cut in: stop / hey mini / unsure / Mini's own word", [
    Voice.cut_in(fake, res("stop")), Voice.cut_in(fake, res("hey", "mini")), Voice.cut_in(fake, res("stop", conf=0.5)),
    Voice.cut_in(fake, res("stop"), "Stopping the music."), Voice.cut_in(fake, res("hey", "mini"), "Stop.")],
    ["stop", "hey mini", "", "", "hey mini"])

hushed = Mac("Daniel", dry_run=False)
played = []
def play_then_cut(cmd):
    played.append(cmd[-1])
    hushed.hush.set()                     # you cut in during the first sentence
hushed._stoppable = play_then_cut
hushed.say(iter(["First.", "Second.", "Third."]))
check("cut in: the rest isn't said", played, ["First."])

st.timing = {"spoke": 100.0, "waited": 0.5, "heard": 100.7, "ai": 100.8, "ai_first": 101.6, "sound": 101.9}
st.report_timing("what is the capital of france")
e = st.latency[-1]
check("timing: where the time went", (e["total"], e["silence"], e["reading"], e["ai"], e["mini"]), (1.9, 0.5, 0.2, 0.8, 0.4))

# ── fixing what Mini heard (panel) ──
fx = Assistant(load_config(), dry_run=True)
saved = []
real_save = settings.save_local
settings.save_local = lambda path, changes: saved.append(changes)      # never the real config.local.toml
fx.correct("And Spotify", "open spotify")
check("fix: saved whole, as heard -> meant", saved[-1], {"corrections": {**fx.corrections}})
check("fix: what was misheard now does what you meant", fx.handle("and spotify").action, "open")
check("fix: only that sentence", fx.handle("open spotify").target, "spotify")
fx.correct("and spotify", "")
check("fix: forgotten", "and spotify" in fx.corrections, False)
for heard, meant in [("", "open spotify"), ("open spotify", "Open Spotify")]:
    try:
        fx.correct(heard, meant)
        check(f"fix refuses {heard!r} -> {meant!r}", "accepted", "refused")
    except ValueError:
        check(f"fix refuses {heard!r} -> {meant!r}", "refused", "refused")
settings.save_local = real_save
base = {"corrections": {"a": "b", "c": "d"}}
settings.merge(base, {"corrections": {"a": "b"}})
check("fix: a forgotten fix stays forgotten (replaced whole)", base, {"corrections": {"a": "b"}})

# ── memory ──
from mini.skills import memory
memory.PATH = Path(tempfile.mkdtemp()) / "memory.json"      # never the real memory.json
mem = Assistant(load_config(), dry_run=True)
said = []
mem.mac.say = lambda text: said.append(text if isinstance(text, str) else " ".join(text))
check("memory: parse", [(i.action, i.target) for i in map(lambda t: parse(t, mem.phrases),
      ["remember that i'm vegetarian", "remember my girlfriend is called sara", "what do you know about me",
       "forget that i'm vegetarian", "forget everything about me"])],
      [("remember", "i m vegetarian"), ("remember", "my girlfriend is called sara"), ("recall", ""),
       ("forget", "i m vegetarian"), ("forget", "*")])
mem.handle("remember that i'm vegetarian")
mem.handle("remember my girlfriend is called sara")
check("memory: said back as 'you'", said[-1], "Got it. I'll remember that your girlfriend is called sara.")
mem.handle("what do you know about me")
check("memory: recall", said[-1], "You told me: you're vegetarian. your girlfriend is called sara.")
check("memory: in the AI prompt", ('"i m vegetarian"' in mem.ai_prompt("x"), '"i m vegetarian"' in mem.talk_prompt()), (True, True))
mem.handle("forget that i am vegetarian")
check("memory: forget the closest one", [f["fact"] for f in memory.facts()], ["my girlfriend is called sara"])
mem.handle("forget everything about me")
mem.handle("yes")
check("memory: forget everything after yes", memory.facts(), [])
check("memory: panel add + forget", (mem.change_memory({"add": "I like short answers"}),
      mem.change_memory({"forget": "I like short answers"})), (["I like short answers"], []))

# ── news (feeds faked: no network) ──
RSS = (b'<rss><channel><title>BBC News</title>'
       b'<item><title>Storm hits the coast</title><description>Floods &amp; rescues in the south.</description></item>'
       b'<item><title>Apple shows a new Mac</title><description>&lt;p&gt;It is fast.&lt;/p&gt;</description></item>'
       b'<item><title>Elections called</title><description>Vote in March.</description></item>'
       b'<item><title>Fourth story</title></item></channel></rss>')
ATOM = (b'<feed xmlns="http://www.w3.org/2005/Atom"><title>The Verge</title>'
        b'<entry><title>Apple Vision update</title><content type="html">&lt;b&gt;New&lt;/b&gt; things</content></entry></feed>')
check("news: RSS", news.read_feed(RSS)[1][1], {"title": "Apple shows a new Mac", "summary": "It is fast."})
check("news: Atom", news.read_feed(ATOM), ("The Verge", [{"title": "Apple Vision update", "summary": "New things"}]))
nw = Assistant(load_config(), dry_run=True)
nw.cfg["news"] = {"feeds": ["top https://bbc.test/rss", "tech https://verge.test/rss", "local file:///etc/passwd"]}
check("news: only http(s) feeds", list(news.feeds(nw.cfg)), ["top", "tech"])
check("news: parse", [(i.action, i.target) for i in map(lambda t: parse(t, nw.phrases),
      ["what's the latest news", "tech news", "any news about apple", "what's going on in tech", "headlines"])],
      [("news", ""), ("news", "tech"), ("news", "apple"), ("news", "tech"), ("news", "")])
got = []
news._get = lambda url: got.append(url) or (RSS if "bbc" in url else ATOM)
said = []
nw.mac.say = lambda text: said.append(text if isinstance(text, str) else " ".join(text))
nw.handle("what's the latest news")
check("news: reads three", said[-1], "Here's the latest news. One: Storm hits the coast. Two: Apple shows a new Mac. "
      "Three: Elections called.")
check("news: the follow-up window opens", nw.last_answer[1] == said[-1], True)
check("news: headlines go to the AI", ("4. Fourth story" in nw.ai_prompt("tell me more about the second one"),
                                       "Floods & rescues" in nw.ai_prompt("x")), (True, True))
nw.handle("any news about apple")
check("news: search all feeds, cached", (said[-1], got),
      ("Here's the news about apple. One: Apple shows a new Mac. Two: Apple Vision update.",
       ["https://bbc.test/rss", "https://verge.test/rss"]))
news._get = lambda url: (_ for _ in ()).throw(OSError("offline"))
news._cache.clear()
nw.handle("tech news")
check("news: offline", said[-1], "I couldn't get the news right now.")
news.last["t"] = 0
check("news: old headlines leave the prompt", "Fourth story" in nw.ai_prompt("x"), False)

# ── "close it": the last app ──
it = Assistant(load_config(), dry_run=True)
it.last_app = "Spotify"
check("it: the last app", (it.resolve_it("close it"), it.resolve_it("open that again"), it.resolve_it("close the window")),
      ("close Spotify", "open Spotify", "close the window"))
app_name = it.apps.resolve("photoshop")
check("it: the app named just before", it.split_commands("open photoshop and close it"),
      ["open photoshop", f"close {app_name}"])
it.talk = {"history": [], "summary": "", "last": time.time()}
it.voice = SimpleNamespace(apple=False)
check("conversation: Apple's recognizer, patient", it.listening_style(), {"apple": True, "patient": True})

# ── push to talk ──
import queue
pt = Assistant(load_config(), dry_run=True)
pt.q = queue.Queue()
for _ in range(5):
    pt.q.put(np.zeros((BLOCK, 1), np.int16))
pt.voice = SimpleNamespace(set_of_the_moment=lambda phrases: None)
got_audio, ran = [], []
pt.hear = lambda audio, seconds=0, commands_only=False: got_audio.append(len(audio)) or "what time is it"
pt.handle_and_follow_up = lambda text: ran.append(text)
pt.set_ptt(True)
threading.Timer(0.3, pt.set_ptt, [False]).start()
pt.push_to_talk([b"first"])
check("push to talk: records while held, then runs it once", (got_audio[0] >= 6, ran, pt.ptt.is_set()),
      (True, ["what time is it"], False))

print(f"\nFAILS: {fails}")
sys.exit(fails > 0)
