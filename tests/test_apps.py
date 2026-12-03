"""Plain checks: apps, goodnight, features and custom, modes put, undo that"""
from common import *  # noqa: F401,F403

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

apps = AppIndex(["Spotify", "Brave Browser", "Adobe Premiere Pro 2026"]).resolve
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

# ── welcome and screen (skills) ──
from mini.skills import welcome
wa = Assistant(load_config(), dry_run=True)
wsaid, wopened = [], []
wa.say, wa.mac.play, wa.mac.open_app = wsaid.append, lambda *a, **k: None, wopened.append
wa.cfg["welcome"] = {"greeting": True, "open_apps": ["spotify"], "idle_minutes": 30}
wa.last_active = 0
welcome.woken(wa)
check("welcome: greets and opens apps after a while away", (len(wsaid), wopened), (1, ["Spotify"]))
wsaid.clear(); wa.last_active = time.time()
welcome.woken(wa)
check("welcome: quiet when you were just here", wsaid, [])
locked = []
wa.mac.lock, wa.mac.display_sleep = lambda: locked.append("lock"), lambda: locked.append("sleep")
wa.handle("lock the screen"); wa.handle("go to sleep")
check("screen: lock and sleep", (locked, wsaid), (["lock", "sleep"], ["Screen off."]))

# ── music down while Mini listens ──
calls = []
da = Assistant(load_config(), dry_run=True)
da.mac.duck, da.mac.unduck = (lambda: calls.append("down")), (lambda: calls.append("up"))
def boom():
    calls.append("run")
    raise RuntimeError("a command failed")
try:
    da.music_low(boom)
except RuntimeError:
    pass
check("music: turned down while listening, and back up even when a command fails", calls, ["down", "run", "up"])
# ── "hey mini" a bit too quietly, then again: wakes ──
from mini.voice import Voice
v = Voice.__new__(Voice)
v.wake_phrase, v.min_conf, v.near_miss = "hey mini", 0.9, 0.0
said = lambda conf: {"result": [{"word": "hey", "conf": conf, "start": 1.0}, {"word": "mini", "conf": conf, "start": 1.2}]}
check("wake: a near miss alone doesn't wake", v.wake_start(said(0.87)), None)
check("wake: said again right after a near miss, it does", v.wake_start(said(0.82)), 1.0)
check("wake: a mumble far below doesn't count as a near miss", (v.wake_start(said(0.5)), v.wake_start(said(0.8))), (None, None))
v.near_miss = time.time() - 30
check("wake: a near miss long ago doesn't help", v.wake_start(said(0.8)), None)
# ── just "hey mini", then quiet: wakes without waiting out Vosk ──
import json as _json
import numpy as _np
from mini import voice as _voice
loud, hush_ = (_np.full(512, 8000, _np.int16).tobytes(), _np.zeros(512, _np.int16).tobytes())
part = lambda t: _json.dumps({"partial": t})
v.partial, v.partial_blocks, v.partial_peak = "", 0, 0.0
fired = [v.wake_settled(part("hey"), loud), v.wake_settled(part("hey mini"), loud)]
fired += [v.wake_settled(part("hey mini"), hush_) for _ in range(_voice.WAKE_SETTLE_BLOCKS)]
check("wake: 'hey mini' then quiet -> settled once, after the quiet", (any(fired[:-1]), fired[-1]), (False, True))
v.partial, v.partial_blocks, v.partial_peak = "", 0, 0.0
still_talking = [v.wake_settled(part("hey mini"), loud) for _ in range(30)]
check("wake: still talking after 'hey mini' (no new word yet) -> not settled", any(still_talking), False)
v.partial, v.partial_blocks, v.partial_peak = "", 0, 0.0
other = [v.wake_settled(part("hey many people"), hush_) for _ in range(30)]
check("wake: quiet after something else -> not settled", any(other), False)
# ── no wake word: talk the command list bent into a command is ignored ──
class _FreeRead:
    text = ""
    def __init__(self, *a): pass
    def AcceptWaveform(self, _): return False
    def FinalResult(self): return _json.dumps({"text": _FreeRead.text})
v.Rec, v.model, v.free_read = _FreeRead, None, None
for free, command, want in [("oh so it's going to be rainy today", "open music", False),
                            ("open spotify", "open spotify", True),
                            ("set a timer for five minutes", "set a timer for", True),
                            ("hey mini what time is it", "what time is it", True), ("", "next song", False)]:
    _FreeRead.text = free
    check(f"follow-up: heard {free!r} as {command!r} -> {'run' if want else 'ignored'}", v.sounds_like(command, [b""]), want)
finish()
