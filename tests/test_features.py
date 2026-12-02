"""Plain checks: phase 1 + 2, traffic and places, weather, bug-hunt, calls:, usage:"""
from common import *  # noqa: F401,F403

calls = []
# ── phase 1 + 2: music, disk, schedule, exports, projects ──
from datetime import timedelta
import os

from mini.skills.exports import ExportWatcher, spoken_name
from mini.skills.projects import create_project
from mini.skills.schedule import due_entries
from mini.skills import calls as callsk, disk
real_free_gb = disk.free_gb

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
disk.free_gb = lambda _: 5
disk.check(a)
disk.check(a)
check("disk: warns once when low", sum("Heads up" in c[-1] for c in calls if c[0] == "say"), 1)
b = Assistant(load_config(), dry_run=True)                 # "after a restart"
disk.low = False
b.state = dict(a.state)
b.mac._run = lambda *cmd, wait=True: calls.append(cmd)
calls.clear()
disk.free_gb = lambda _: 5
disk.check(b)
check("disk: no repeat after a restart the same day", sum("Heads up" in c[-1] for c in calls if c[0] == "say"), 0)
disk.free_gb = lambda _: 100
disk.check(b)
check("disk: re-arms after space is freed", b.state.get("disk_warned_on"), "")
calls.clear()
disk.free_gb = lambda _: 0.4
disk.check(b)
disk.free_gb = lambda _: 30
disk.check(b)
check("disk: a short dip (one low reading) doesn't warn", sum("Heads up" in c[-1] for c in calls if c[0] == "say"), 0)
disk.free_gb = lambda _: 0.4
disk.check(b); disk.check(b)
check("disk: says the number with its decimal", [c[-1] for c in calls if c[0] == "say"][-1:], ["Heads up: only 0.4 gigabytes free."])
disk.free_gb = real_free_gb
for text, want in [("what is a lock screen", False), ("how long to boil an egg", False),
                   ("what is the nearest star to earth", False), ("lock the screen", "lock"), ("go to sleep", "sleep"),
                   ("how long to get home", "traffic"), ("what s the nearest pharmacy", "near"),
                   ("stop the timer", "reminders_clear")]:
    got = parse(text, PHRASES)
    check(f"question vs command: {text!r}", got.action if want else got.action in ("lock", "sleep", "traffic", "near"), want)

said = []
# ── traffic and places (Apple Maps faked: no network) ──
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
cfg = load_config()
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
    remskill.store = ReminderStore(Path(d) / "reminders.json")
    remskill.store.add(Reminder("r1", 100, "first")); remskill.store.add(Reminder("r2", 100, "second"))
    rang = []
    def flaky_ring(title, message, spoken, sound=True):
        rang.append(message)
        if message == "first":
            raise OSError("no audio device")
    q.ring = flaky_ring
    disk.next_check = callsk.next_check = 9e12
    try:
        q.background_tick()
    except OSError:
        pass
    check("reminders: one failing to ring doesn't lose the other", [r.id for r in remskill.store.items], ["r2"])
    q.background_tick()
    check("reminders: the other rings next, then is gone", (rang, remskill.store.items), (["first", "second"], []))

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

# ── bug-hunt fixes ──
toml_text = settings.dumps({"assistant": {"name": "Mi\tni", "greeting": "line\u0001 \"quoted\" back\\slash"}})
check("settings: tabs and control characters still give valid TOML",
      tomllib.loads(toml_text)["assistant"], {"name": "Mi\tni", "greeting": "line\u0001 \"quoted\" back\\slash"})
from mini.skills import schedule as sched_mod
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

real_run = helpers.run
# ── calls: the wake word rests while a call app uses the mic ──
b = Assistant(load_config(), dry_run=True)
b.q = object()
helpers.run = lambda name, *args, **kw: {"call": True, "app": "Zoom"} if name == "calls" else {}
callsk.check(b)
check("call: one reading isn't a call yet (an app can grab the mic for a moment)", b.in_call, "")
callsk.check(b)
check("call: noticed on the second reading, shown in status", (b.in_call, b.status()["call"]), ("Zoom", "Zoom"))
b.ignore_call()
callsk.check(b); callsk.check(b)
check("call: 'not in a call' keeps the wake word on while that app holds the mic", b.in_call, "")
helpers.run = lambda name, *args, **kw: {"call": False, "app": ""}
callsk.check(b)
check("call: hung up", b.in_call, "")
helpers.run = lambda name, *args, **kw: {"call": True, "app": "Zoom"}
callsk.check(b); callsk.check(b)
check("call: after the app let go of the mic, a new call counts again", b.in_call, "Zoom")
helpers.run = lambda name, *args, **kw: {"call": False, "app": ""}
callsk.check(b)
check("call: hung up at once", b.in_call, "")
def broken(*args, **kw):
    raise RuntimeError("the calls helper couldn't be built")
helpers.run = broken
callsk.check(b)
check("call: no helper -> no crash, retried later", (b.in_call, callsk.next_check > time.time() + 60), ("", True))
b.cfg["wake"]["pause_in_calls"] = False
check("call: setting off -> not watched", callsk.watching(b), False)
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

# ── background skills run from tick() ──
from mini import health
t = Assistant(load_config(), dry_run=True)
rung = []
t.ring = lambda title, message, spoken, sound=True: rung.append(spoken)
t.cfg["schedule"] = [{"at": datetime.now().strftime("%H:%M"), "say": "stand up"}]
disk.next_check = callsk.next_check = float("inf")
t.background_tick(); t.background_tick()
check("schedule: said once from its tick", rung, ["stand up"])
disk.free_gb = lambda _: 50
check("disk: free space in status and Health while on", (t.status()["disk_free_gb"], "Disk" in [c["name"] for c in health.checks(t)]), (50, True))
t.cfg["features"]["disk"] = False
check("disk: neither while off", ("disk_free_gb" in t.status(), "Disk" in [c["name"] for c in health.checks(t)]), (False, False))
disk.free_gb = real_free_gb

# ── skill order keeps the old rule order ──
for text, want in [("where is the nearest storage unit", "near"), ("new project storage", "project"),
                   ("click nearest supermarket", "near"), ("new project drive to work", "traffic")]:
    check(f"order: {text!r} -> {want}", parse(text, PHRASES).action, want)
check("weather needs maps", __import__("mini.skills.weather").skills.weather.NEEDS, ["maps"])

finish()
