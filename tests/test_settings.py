"""Plain checks: voices, settings from the panel, activity survives, fixing what Mini heard"""
from common import *  # noqa: F401,F403

# ── voices ──
from mini.actions import Mac
from mini.skills.piper import PiperVoice
m = Mac("Daniel", dry_run=False, rate=160, voices=[PiperVoice(Path("/nonexistent/voice.onnx"), 160)])
said = []
m._stoppable = lambda cmd: said.append(tuple(cmd))
m.say("hi")
check("broken Piper falls back to say (with rate)", said, [("say", "-v", "Daniel", "-r", "160", "hi")])

# ── settings from the panel ──
import tomllib

from mini import settings

check("settings: AI order and model can be changed",
      settings.check({"ai": {"providers": ["ollama", "deepseek"], "deepseek": {"model": "deepseek-flash"}}}),
      {"ai": {"providers": ["ollama", "deepseek"], "deepseek": {"model": "deepseek-flash"}}})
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
                 ({"chill": {"shortcuts": ["No Such Shortcut"]}}, "a new shortcut that doesn't exist")]:
    try:
        settings.check_commands(bad, {}, apps)
        check(f"modes: refuses {why}", False, True)
    except ValueError:
        check(f"modes: refuses {why}", True, True)

# A mode with an app that isn't installed (Docker) never blocks saving another mode, or removing it.
saved = {"work": {"say": "Work.", "open": ["Spotify", "Docker"]}, "chill": {"say": "Relax.", "open": ["Spotify"]}}
edited = {**saved, "chill": {"say": "Relax now.", "open": ["Spotify", "Brave Browser"]}}
check("modes: saving B works while mode A has a missing app",
      settings.check_commands(edited, saved, apps)["chill"]["open"], ["Spotify", "Brave Browser"])
removed = {**saved, "work": {"say": "Work.", "open": ["Spotify"]}}
check("modes: the missing app can be removed from mode A", settings.check_commands(removed, saved, apps)["work"]["open"], ["Spotify"])
check("modes: a shortcut already saved isn't checked again",
      settings.check_commands({"x": {"shortcuts": ["Gone"]}}, {"x": {"shortcuts": ["Gone"]}}, apps)["x"]["shortcuts"], ["Gone"])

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
remskill.store = ReminderStore(Path(tempfile.mkdtemp()) / "r.json")
remskill.store.add(Reminder("abc", 9e12, "stretch"))
req = urllib.request.Request(f"http://127.0.0.1:{port}/reminders/delete", data=b'{"id": "abc"}', headers=JSON)
check("http: delete one reminder", (json.load(urllib.request.urlopen(req))["deleted"], remskill.store.items), (True, []))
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
fresh_cfg, old_root = load_config(), hm.DATA
with tempfile.TemporaryDirectory() as d:
    hm.DATA = Path(d)                                         # state.json and reminders go here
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
        hm.DATA = old_root
        Assistant.save_state = lambda self, **changes: self.state.update(changes)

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

finish()
