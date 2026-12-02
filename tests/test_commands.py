"""Plain checks: commands, several commands, close it, what can you do, skills:"""
from common import *  # noqa: F401,F403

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
PH = grammar_phrases([], list(PHRASES), [p for s in skills.SKILLS for p in s.PHRASES])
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

m = Assistant(load_config(), dry_run=True)
# ── several commands in one sentence ──
for text, want in [("what's the weather and close photoshop", ["what's the weather", "close photoshop"]),
                   ("close photoshop and spotify", ["close photoshop", "close spotify"]),
                   ("volume up, then next song", ["volume up", "next song"]),
                   ("remind me to buy milk and eggs", ["remind me to buy milk and eggs"]),
                   ("what's the difference between rain and snow", ["what's the difference between rain and snow"])]:
    check(f"several commands: {text!r}", m.split_commands(text), want)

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

said, b = [], Assistant(load_config(), dry_run=True)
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
from mini.commands import HELP
for s in (s for s in skills.SKILLS if s.ACTIONS):          # welcome has no commands, only woken()
    name = s.__name__.rsplit(".", 1)[1]
    check(f"skill {name}: phrases and examples parse to it",
          [p for p in s.PHRASES + (s.HELP[3] if s.HELP else []) if parse(p, b.phrases).action not in
           {a for x in skills.SKILLS if x.FEATURE == s.FEATURE for a in x.ACTIONS}], [])   # the AI's help: aimodel too
    check(f"skill {name}: has a switch, help, AI line (unless the AI may not run it) and handler",   # aimodel: the AI's help
          (s.FEATURE in settings.FEATURES, len(s.HELP or HELP[s.FEATURE]), bool(s.AI) or s.LOCAL_ONLY >= set(s.ACTIONS) or s.NAME == "ai",
           callable(s.handle)), (True, 4, True, True))
said.clear()
b.handle("what's the time")
check("skill handler runs through handle()", said[-1].startswith("It is "), True)

# Every skill folder has a module.toml the installer can read, matching the code.
for s in skills.SKILLS:
    name, t = s.__name__.rsplit(".", 1)[1], s.MODULE
    check(f"module {name}: module.toml", (t.get("name"), {"label", "about", "default", "online"} <= set(t),
                                          [t["label"], t["about"]] if s.HELP else None),
          (name, True, list(s.HELP[:2]) if s.HELP else None))

# Optional parts: a skill without them gets the defaults; one with them is called while it's on.
from mini import commands, health
check("skills: optional parts filled in", all(hasattr(s, k) for s in skills.SKILLS for k in commands.OPTIONAL), True)
ticks = []
fake = SimpleNamespace(**commands.OPTIONAL)
vars(fake).update(FEATURE="fake", tick=lambda a, now: ticks.append(now), prompt=lambda a, text: "\nFAKE " + text,
                       status=lambda a: {"fake": 1}, health=lambda a: [health.item("Fake", True, "fine")])
skills_before = list(commands.SKILLS)
commands.SKILLS.append(fake)
from mini.skills import calls as callsk, disk
disk.next_check = callsk.next_check = float("inf")
b.background_tick()
check("hooks: tick, prompt, status, health", (len(ticks), "FAKE hi" in aimod.ai_prompt(b, "hi"), b.status()["fake"],
                                             "Fake" in [c["name"] for c in health.checks(b)]), (1, True, 1, True))
b.cfg["features"]["fake"] = False
ticks.clear(); b.background_tick()
check("hooks: nothing while the feature is off", (ticks, "fake" in b.status(), "FAKE" in aimod.ai_prompt(b, "hi")), ([], False, False))
commands.SKILLS[:] = skills_before

# A skill that's off adds nothing: no grammar sentences, no AI words.
off = Assistant(load_config(), dry_run=True)
off.cfg["features"]["weather"] = False
check("off skill: not in the AI's command list", ("what's the weather" in aimod.ai_prompt(off, "x"), "what time is it" in aimod.ai_prompt(off, "x")), (False, True))
check("off skill: not in the grammar", "will it rain" in grammar_phrases([], [], [p for s in off.skills_on("PHRASES") for p in s.PHRASES]), False)

finish()
