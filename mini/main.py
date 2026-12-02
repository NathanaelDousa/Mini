"""Mini — "hey mini, <command>". Clap twice to wake the Mac; "hey mini, shut down" for goodnight.

  ./run.sh               normal mode
  ./run.sh --calibrate   shows live loudness so you can tune the clap threshold
  ./run.sh --type        type commands instead of speaking (no mic needed)
  ./run.sh --apps        list the apps it found
  ./run.sh --update      get the newest Mini (git pull, packages, helpers, Mini.app), then restart
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from typing import Callable
from pathlib import Path

from rapidfuzz import fuzz, process

from .actions import IS_MAC, Mac
from .apps import AppIndex
from .clap import ClapDetector
from .commands import HELP, OPEN_ENDED, Intent, normalize, parse
from .reminders import ReminderStore, describe, parse_reminder
from . import ai, helpers, kokoro, maps, menus, server, settings, skills
from .exports import ExportWatcher, spoken_name
from .projects import create_project
from .skills import memory, news
from .schedule import due_entries
from .voice import BLOCK, RATE, Voice

ROOT = Path(__file__).resolve().parent.parent

# Which [features] switch each built-in intent belongs to. Anything not listed is always on.
FEATURE = {"open": "apps", "close": "apps", "sleep": "screen",
           "lock": "screen", "remind": "reminders", "reminders_list": "reminders",
           "reminders_clear": "reminders", "goodnight": "goodnight",
           "project": "projects", "ask": "ai", "traffic": "maps", "near": "maps",
           "menu": "menus", "shortcut": "shortcuts",
           **{action: s.FEATURE for action, s in skills.BY_ACTION.items()}}
# Conversation ("let's talk"): only a small rolling history is sent, so a turn costs a few
# hundred tokens instead of the thousands of the full command/app/menu list.
IT = re.compile(r"^(open|close|quit|launch|start)( it| that| this)( app| again)?$")   # "close it"
# An AI answer that offers something: only then does a "yes" go back to the AI (not a stray "yeah").
OFFER = re.compile(r"\b(if you'?d like|if you want|want me to|shall i|should i|would you like)\b", re.I)
PTT_MAX_SECONDS = 20          # push to talk: the longest one command can be
TALK_KEEP = 6            # messages kept word for word (three back-and-forths)
TALK_CHARS = 1200        # ...and at most this many characters of them
TALK_SUMMARY = 300       # older questions folded into one line of at most this many characters
TALK_IDLE = 120          # seconds without a turn before the conversation is forgotten
# Finder's "available" space for the path in argv (JavaScript for Automation: no extra package)
FINDER_FREE = ('function run(argv) { ObjC.import("Foundation"); var v = Ref(); '
               '$.NSURL.fileURLWithPath(argv[0]).getResourceValueForKeyError(v, '
               '$.NSURLVolumeAvailableCapacityForImportantUsageKey, null); return v[0].js }')
ANSWER_LENGTH = {"short": ("one short sentence", 200, 100),      # [ai] answer_length: (told, max tokens, in a conversation)
                 "normal": ("at most two short sentences", 300, 150),
                 "detailed": ("up to five sentences", 600, 400)}
TALK_END = {"thanks", "thank you", "thanks mini", "thank you mini", "stop", "that s all thanks"}
# One way to say each command, for the AI (every variant would cost tokens for nothing).
# Never goodnight: the AI may not run it.
AI_COMMANDS = ", ".join(["go to sleep, lock, what are my reminders, clear my reminders, save, undo, new tab",
                         *(s.AI for s in skills.SKILLS)])
# Commands whose text can be any words, so the audio is re-read without the command vocabulary.
FREE_TEXT = {"remind", "project", "ask", "near", "menu", "shortcut", *(a for s in skills.SKILLS for a in s.FREE_TEXT)}
# Never run by the AI, and never sent to it first (AI mode "always").
LOCAL_ONLY = {"goodnight", "cancel", *(a for s in skills.SKILLS for a in s.LOCAL_ONLY)}


def load_config() -> dict:
    """config.toml, with your own config.local.toml (not in git) on top of it."""
    with open(ROOT / "config.toml", "rb") as f:
        cfg = tomllib.load(f)
    local = ROOT / "config.local.toml"
    if local.exists():
        with open(local, "rb") as f:
            settings.merge(cfg, tomllib.load(f))
    return cfg


class Assistant:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.cfg = cfg
        a = cfg["assistant"]
        dry = dry_run or not IS_MAC
        self.mac = Mac(a["voice"], dry, a.get("rate", 0), self.piper_model(), None if dry else self.kokoro_voice())
        self.apps = AppIndex.from_system(cfg.get("aliases", {}))
        self.commands = cfg.get("commands", {})
        self.corrections = {normalize(k): v for k, v in cfg.get("corrections", {}).items()}
        self.ptt = threading.Event()             # the push-to-talk shortcut is held down
        self.last_app = ""                       # for "close it": the last app opened or closed
        # "work", "work mode" and any extra phrases all trigger [commands.work]
        self.phrases = {normalize(p): name for name, c in self.commands.items()
                        for p in [name, f"{name} mode", *c.get("phrases", [])]}
        self.reminders = ReminderStore(ROOT / "reminders.json")
        self.shortcuts = menus.shortcut_names() if self.on("shortcuts") else []   # your Apple Shortcuts
        self.pending_confirm: tuple[Callable[[], None], float] | None = None   # (what to do, when) waiting for "yes"
        self.menu_choice: tuple[list[list[str]], float] | None = None   # (submenu items, when) waiting for "which one"
        self.speak_lock = threading.Lock()
        self.handle_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.last_active = 0.0
        self.paused = False                      # microphone off (menu bar / panel)
        self.in_call = ""                        # the call app while you're in a call: the wake word rests
        self.call_seen = self.call_ignored = ""  # the last reading; a "call" you said isn't one
        self.undo_list: list[tuple[str, Callable[[], None], float]] = []   # (what it says, how, when)
        self.recent = collections.deque(maxlen=12)   # what was heard and said, for the UIs
        # Small things worth keeping across restarts (saving settings restarts Mini):
        # today's activity chart and the day the disk warning was given.
        self.state_path = ROOT / "state.json"
        try:
            self.state = json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            self.state = {}
        kept = self.state.get("activity", {})
        ok = lambda counts: counts if isinstance(counts, list) and len(counts) == 96 else [0] * 96
        # Commands per 15 minutes, today and the day before: the panel shows the last 24 hours.
        self.activity, self.activity_prev = ok(kept.get("counts")), ok(kept.get("prev"))
        try:
            self.activity_day = date.fromisoformat(kept["day"])
        except (KeyError, TypeError, ValueError):
            self.activity_day = date.min
        self.recent.extend(self.state.get("recent", [])[-12:])
        self.mic_name = ""
        self.mic_alive = time.time()            # last time the mic gave anything but pure zeros (health.py)
        self.q: queue.Queue | None = None
        self.detector: ClapDetector | None = None
        self.muted_by_goodnight = False
        self.ai_question: tuple[str, str, float] | None = None   # (what you said, what the AI asked, when)
        self._disk, self.disk_low = (0.0, 0.0), False         # free_gb() cache; last disk check was low
        self.last_answer: tuple[str, str, float] | None = None   # (what you said, what the AI answered, when)
        # The conversation in progress: {"history": [...], "summary": str, "last": time}. Memory only.
        self.talk: dict | None = None
        self.voice: Voice | None = None
        # How quick replies are: when you stopped talking, Mini understood, the AI started and
        # answered, the first sound. One command at a time; the last 20 go to the panel.
        self.timing: dict = {}
        self.latency = collections.deque(maxlen=20)
        self.mac.on_sound = lambda: self.lap("sound")
        self.loop_thread: threading.Thread | None = None   # the mic loop: the only one that may cut in
        self.cut_in = ""                                    # "stop" or the wake phrase: you talked over Mini
        # Not normalize(): that strips a leading "hey", which is part of the wake phrase.
        # Never empty (config.local.toml edited by hand): an empty phrase would wake on every sentence
        self.wake_phrase = " ".join(str(cfg.get("wake", {}).get("phrase", "")).lower().split()) or "hey mini"
        # For the panel's setup: mic level now, the last loud sound and the last wake phrase heard.
        self.live = {"level": 0.0, "sound": None, "wake": None, "listening": False, "mic": "", "state": "",
                     "threshold": cfg["clap"]["threshold"], "wake_phrase": self.wake_phrase,
                     "min_conf": cfg.get("wake", {}).get("min_confidence", 0.9)}

    def piper_model(self) -> Path | None:
        """tts = "piper" or "auto" (Piper if it was installed with ./install.sh --piper, else `say`)."""
        a = self.cfg["assistant"]
        model = ROOT / a.get("piper_voice", "models/piper/en_US-lessac-medium.onnx")
        tts = a.get("tts", "auto")
        # find_spec checks Piper is installed without importing it: an import would load its
        # ONNX runtime into memory for good, and the point is to hold nothing between sentences.
        ok = model.exists() and importlib.util.find_spec("piper") is not None
        if tts == "piper" and not ok:
            print("Piper isn't installed. Run ./install.sh to add it. Using the macOS voice.")
        return model if tts in ("piper", "auto", "kokoro") and ok else None   # also Kokoro's backup

    def kokoro_voice(self, name: str = "") -> kokoro.KokoroVoice | None:
        """tts = "kokoro": the realistic voice, if installed (./install.sh --kokoro); else Piper."""
        a = self.cfg["assistant"]
        if a.get("tts") != "kokoro" and not name:
            return None
        if not kokoro.installed(ROOT / "models/kokoro"):
            print("Kokoro isn't installed. Run ./install.sh --kokoro to add it. Using Piper.")
            return None
        rate = a.get("rate", 0)
        return kokoro.KokoroVoice(ROOT / "models/kokoro", name or a.get("kokoro_voice", "af_heart"),
                                  rate / 175 if rate else 1.0)

    def voice_name(self) -> str:
        if self.mac.kokoro:
            return f"Kokoro, {kokoro.VOICES.get(self.mac.kokoro.voice, self.mac.kokoro.voice).split(' (')[0]}"
        return "Piper" if self.mac.piper_model else f"macOS {self.cfg['assistant']['voice']}"

    def on(self, feature: str | None) -> bool:
        return feature is None or self.cfg.get("features", {}).get(feature, True)

    def skills_on(self, hook: str) -> list:
        """The skills that are on and have this optional part (tick, prompt, status, health)."""
        return [s for s in skills.SKILLS if getattr(s, hook) and self.on(s.FEATURE)]

    def unmute_after_goodnight(self) -> None:
        """Goodnight mutes the Mac; undo that so the next reply or reminder is heard."""
        if self.muted_by_goodnight:
            self.mac.volume("unmute")
            self.muted_by_goodnight = False

    def say(self, text) -> None:
        """Say `text`: a string, or sentences as they come in (see ask_spoken). From the mic loop,
        you can cut in with "stop" or the wake phrase (self.cut_in says which)."""
        said: list[str] = []
        parts = [text] if isinstance(text, str) else text
        done = threading.Event()
        watcher = None
        if (threading.current_thread() is self.loop_thread and self.voice and self.q
                and self.cfg["listen"].get("cut_in", True) and not self.in_call):
            watcher = threading.Thread(target=self.watch_cut_in, args=(done, said), daemon=True)
            watcher.start()
        before, self.live["state"] = self.live.get("state", ""), "talking"
        try:
            with self.speak_lock:
                self.mac.say(said.append(s) or s for s in parts)
        finally:
            self.live["state"] = before
            done.set()
            if watcher:
                watcher.join()
        if said:
            self.remember({"t": time.time(), "said": " ".join(said)})

    def watch_cut_in(self, done: threading.Event, saying: list[str]) -> None:
        """While Mini talks: reads the mic for "stop" or the wake phrase, and stops the voice.
        Measured on Mini's real echo (tests/bench_cut_in.py): 44 of 45 heard, no false stops."""
        rec = self.voice.new_cut_in()
        while not done.is_set():
            if self.ptt.is_set():                     # push to talk while Mini talks: stop, listen
                self.cut_in = "ptt"
                self.mac.hush.set()
                return
            try:
                block = bytes(self.q.get(timeout=0.05))
            except queue.Empty:
                continue
            if rec.AcceptWaveform(block) and (hit := self.voice.cut_in(json.loads(rec.Result()), " ".join(saying))):
                print(f"  ✋ you cut in: {hit}")
                self.cut_in = hit
                self.mac.hush.set()
                return

    def lap(self, name: str) -> None:
        """Note when a step of the current voice command happened (the first time only)."""
        if self.timing:
            self.timing.setdefault(name, time.time())

    def report_timing(self, said: str) -> None:
        """One line: where the time went between you stopping talking and Mini answering."""
        t, self.timing = self.timing, {}
        if not t.get("spoke"):
            return
        end = t.get("sound") or time.time()
        ai_end = t.get("ai_first") or t.get("ai_done")
        entry = {"t": round(time.time()), "said": said[:60], "total": end - t["spoke"],
                 "silence": t["waited"], "reading": t["heard"] - t["spoke"] - t["waited"],
                 "ai": ai_end - t["ai"] if "ai" in t and ai_end else 0.0, "sound": "sound" in t}
        entry["mini"] = entry["total"] - entry["silence"] - entry["reading"] - entry["ai"]
        entry = {k: round(v, 2) if isinstance(v, float) else v for k, v in entry.items()}
        self.latency.append(entry)
        print(f"  ⏱  {entry['total']:.2f} s from you to {'Mini talking' if entry['sound'] else 'done'}: "
              f"waiting for silence {entry['silence']:.2f}, reading {entry['reading']:.2f}, "
              f"AI {entry['ai']:.2f}, Mini {entry['mini']:.2f}")

    # ── for the web panel and menu bar (server.py) ──
    def status(self) -> dict:
        a = self.cfg["assistant"]
        return {
            "name": a["name"],
            "paused": self.paused,
            "call": self.in_call,
            "undo": bool(self.undo_list),
            "listening": self.q is not None and not self.paused,      # False in --type mode
            "wake": self.wake_phrase if self.on("wake") else "",
            "voice": self.voice_name(),
            "ai": self.cfg.get("ai", {}).get("providers", []) if self.on("ai") else [],
            "owner": a.get("owner", ""),
            "not_understood": a["not_understood"],
            "mic": self.mic_name,
            "disk_free_gb": self.free_gb(),
            "activity": self.last_24h(),
            "commands": [{"name": n, "say": c.get("say", ""), "open": c.get("open", []),
                          "shortcuts": c.get("shortcuts", [])} for n, c in self.commands.items()],
            "reminders": [{"id": r.id, "message": r.message, "due": r.due} for r in self.reminders.upcoming()],
            "recent": list(self.recent),
            "usage": self.usage(),
            "latency": list(self.latency),
            "corrections": self.corrections,
            "push_to_talk": self.cfg["listen"].get("push_to_talk", "option+m") if self.voice else "",
        } | {k: v for s in self.skills_on("status") for k, v in s.status(self).items()}

    def settings(self) -> dict:
        """What the panel's settings and modes editors show. API keys never leave: only saved or not."""
        c = self.cfg
        values = {group: {k: c.get(group, {}).get(k) for k in rules} for group, rules in settings.EDITABLE.items()
                  if group not in ("features", "ai")}
        values["features"] = {f: self.on(f) for f in settings.FEATURES}
        a = c.get("ai", {})
        values["ai"] = {"providers": a.get("providers", []), "mode": a.get("mode", "fallback"),
                        "answer_length": a.get("answer_length", "normal"),
                        **{p: {k: a.get(p, {}).get(k) for k in settings.EDITABLE["ai"][p]} for p in settings.PROVIDERS}}
        return {
            "values": values,
            "labels": {f: [label, switch] for f, (label, switch, _, _) in HELP.items()},
            "commands": {n: {"say": m.get("say", ""), "open": m.get("open", []), "phrases": m.get("phrases", []),
                             "shortcuts": m.get("shortcuts", []), "screens": m.get("screens", {}),
                             "run": bool(m.get("run"))} for n, m in self.commands.items()},
            # For Ollama: is it running (no key needed).
            "keys": {p: ai.ollama_running() if p == "ollama" else bool(ai.api_key(p)) for p in settings.PROVIDERS},
            "options": {"apps": self.apps.apps, "shortcuts": self.shortcuts, "mics": mics(),
                        "piper": self.piper_model() is not None or (ROOT / "models/piper").exists(),
                        "kokoro": kokoro.installed(ROOT / "models/kokoro"), "kokoro_voices": kokoro.VOICES},
        }

    def window_screens(self, names) -> dict:
        """For the panel's "Use where they are now": {"screens": 2, "apps": {"Spotify": 2}},
        keyed by the names the mode uses."""
        if not isinstance(names, list) or len(names) > 20 or not all(isinstance(n, str) for n in names):
            raise ValueError("apps: expected a list of app names")
        real = {self.apps.resolve(n): n for n in names if self.apps.resolve(n)}
        try:
            reply = self.mac.window_screens(list(real))
        except RuntimeError as e:
            raise ValueError(str(e)) from None
        return {"screens": reply["screens"], "apps": {real[a]: n for a, n in reply["apps"].items() if a in real}}

    def preview(self, tts: str, voice: str) -> None:
        """A sample line in another voice, for the panel's "Listen" button."""
        if tts not in ("piper", "kokoro") or (tts == "kokoro" and voice not in kokoro.VOICES):
            raise ValueError("unknown voice")
        a = self.cfg["assistant"]
        piper = ROOT / a.get("piper_voice", "models/piper/en_US-lessac-medium.onnx") if tts == "piper" else None
        if piper and not piper.exists():
            raise ValueError("Piper isn't installed")
        voice_k = self.kokoro_voice(voice) if tts == "kokoro" else None
        if tts == "kokoro" and not voice_k:
            raise ValueError("Kokoro isn't installed")
        if voice_k:
            voice_k.keep = 5                       # a sample: its ~280 MB worker quits right after
        with self.speak_lock:
            Mac(a["voice"], self.mac.dry_run, a.get("rate", 0), piper, voice_k).say(f"Hi, I'm {a['name']}. This is how I sound.")

    def save_settings(self, body: dict) -> None:
        """Check, save to config.local.toml, then restart so every change takes effect."""
        changes = settings.check(body.get("settings", {}))
        if "commands" in body:
            changes["commands"] = settings.check_commands(body["commands"], self.commands,
                                                         lambda name: self.apps.resolve(name) is not None,
                                                         lambda name: name in self.shortcuts)
        settings.save_local(ROOT / "config.local.toml", changes)
        print("⚙️  settings saved, restarting…")
        self.restart()

    def restart(self) -> None:
        """Start over as a fresh process (same PID, same terminal or launchd job), after the
        HTTP reply has gone out."""
        def again():
            sys.stdout.flush()
            os.execv(sys.executable, [sys.executable, "-u", "-m", "mini", *sys.argv[1:]])
        threading.Timer(0.5, again).start()

    def correct(self, heard: str, meant: str) -> dict:
        """Remember (or with meant="", forget) that when Mini hears `heard`, you mean `meant`.
        Whole sentences only: "open photos" -> "open photoshop" leaves "close photos" alone."""
        heard, meant = normalize(str(heard))[:200], " ".join(str(meant).split())[:200]
        if not heard:
            raise ValueError("what Mini heard is empty")
        if meant and normalize(meant) == heard:
            raise ValueError("that's the same as what Mini heard")
        fixes = dict(self.corrections)
        if meant:
            fixes[heard] = meant
        else:
            fixes.pop(heard, None)
        settings.save_local(ROOT / "config.local.toml", {"corrections": fixes})
        self.corrections = fixes
        return fixes

    def change_memory(self, body: dict) -> list[str]:
        """The panel's Memory card: add a fact or forget one. Returns them all."""
        if not self.on("memory"):
            raise ValueError("Memory is off")
        if body.get("add"):
            memory.add(str(body["add"]))
        elif body.get("forget"):
            memory.remove(str(body["forget"]))
        return [f["fact"] for f in memory.facts()]

    def set_ptt(self, down: bool) -> None:
        """Push to talk (the menu bar shortcut): held down = listening for one command."""
        if down:
            self.ptt.set()
        else:
            self.ptt.clear()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        print("⏸  microphone off" if paused else "▶️  microphone on")

    def days(self, now: datetime) -> tuple[list[int], list[int]]:
        """(today, yesterday) counts per 15 minutes, as of `now`."""
        if self.activity_day == now.date():
            return self.activity, self.activity_prev
        if self.activity_day == now.date() - timedelta(days=1):
            return [0] * 96, self.activity
        return [0] * 96, [0] * 96

    def last_24h(self) -> list[int]:
        """96 slots of 15 minutes; the last one is the current quarter hour."""
        now = datetime.now()
        today, prev = self.days(now)
        slot = (now.hour * 60 + now.minute) // 15
        return prev[slot + 1:] + today[:slot + 1]

    # ── what happens on a command ──
    def handle(self, text: str) -> Intent:
        with self.handle_lock:      # voice, typing and HTTP commands can arrive at the same time
            if fixed := self.corrections.get(normalize(text)):   # a mishearing you fixed in the panel
                print(f"  (fixed: {text!r} -> {fixed!r})")
                text = fixed
            intent = None
            for part in self.split_commands(text):   # "what's the weather and close photoshop"
                intent = self._handle(part)
            return intent

    def split_commands(self, text: str) -> list[str]:
        """Several commands in one sentence, split on "and" / "then" / commas, but only when every
        part is a command we know. "close photoshop and spotify" -> close both. Otherwise the
        whole text, as is ("remind me to buy milk and eggs", "the difference between rain and snow")."""
        parts = [p.strip() for p in re.split(r",?\s+(?:and then|and|then|also)\s+|,\s+", text.strip(), flags=re.I) if p.strip()]
        if len(parts) < 2:
            return [self.resolve_it(text)]
        out, app = [], ""
        for p in parts:
            p = self.resolve_it(p, app)          # "open photoshop and close it"
            intent = parse(p, self.phrases)
            if intent.action in ("open", "close"):
                app = self.apps.resolve(intent.target) or app
            if intent.fallback and out and self.apps.resolve(intent.target):   # "...and spotify": same verb
                verb = parse(out[-1], self.phrases).action
                if verb not in ("open", "close"):
                    return [text]
                p, intent = f"{verb} {p}", parse(f"{verb} {p}", self.phrases)
            if intent.fallback or intent.action in ("unknown", "ask", "talk"):
                return [text]
            out.append(p)
        return out

    def resolve_it(self, text: str, app: str = "") -> str:
        """"close it" -> "close Adobe Photoshop 2026": the app just named, or the last one used."""
        m = IT.match(normalize(text))
        app = app or self.last_app
        return f"{m.group(1)} {app}" if m and app else text

    def is_command(self, text: str) -> bool:
        """A command we know, or several ("what's the weather and close photoshop")?"""
        return all(not parse(p, self.phrases).fallback for p in self.split_commands(text))

    def handle_unlocked(self, text: str) -> Intent:
        """For a command decided while already inside handle() (the AI's pick)."""
        return self._handle(text, ai_first=False)

    def ai_handles_everything(self) -> bool:
        return self.on("ai") and self.cfg.get("ai", {}).get("mode") == "always"

    def _handle(self, text: str, ai_first: bool = True) -> Intent:
        intent = parse(text, self.phrases)
        print(f"  heard: {text!r} -> {intent.action} {intent.target}")
        self.remember({"t": time.time(), "heard": text, "action": intent.action, "target": intent.target})
        now = datetime.now()
        self.activity, self.activity_prev = self.days(now)
        self.activity_day = now.date()
        self.activity[(now.hour * 60 + now.minute) // 15] += 1
        self.save_state(activity={"day": now.date().isoformat(), "counts": self.activity, "prev": self.activity_prev})
        m = self.mac
        # AI mode "always": the AI hears everything first. Goodnight, cancel and commands with
        # `run` stay local (the AI may never run those). No AI reachable: handled offline below.
        confirm, self.pending_confirm = self.pending_confirm, None   # anything but "yes" drops it
        choice, self.menu_choice = self.menu_choice, None             # "Export: Media, Captions. Which one?"
        if (choice and time.time() - choice[1] < 30 and intent.action in ("open", "menu")
                and self.menu(intent.target, from_ai=not ai_first, cutoff=60, within=choice[0])):
            return intent
        talking = intent.action == "talk" or self.talking()
        if talking and self.converse(text, intent):
            return intent
        local_only = talking or intent.action in LOCAL_ONLY or intent.action == "yes" or (
            intent.action == "custom" and "run" in self.commands[intent.target])
        ai_tried = ai_first and self.ai_handles_everything() and not local_only
        if ai_tried and self.ask_ai(text, offline_ok=True):
            return intent
        if not self.on(FEATURE.get(intent.action)):
            self.say(self.cfg["assistant"]["not_understood"])
        elif intent.action == "yes":
            if confirm and time.time() - confirm[1] < 30:
                self.last_answer = None
                confirm[0]()
            elif ((self.ai_question and time.time() - self.ai_question[2] < 30)      # "Want me to open News?"
                  or (self.last_answer and time.time() - self.last_answer[2] < 30
                      and OFFER.search(self.last_answer[1]))):                  # "…if you'd like." "yes please"
                self.ask_ai(text)
            else:                                  # a "yeah" in the room, nothing was asked: say nothing
                print("  (yes, but nothing to confirm)")
        elif intent.action == "menu":
            if not self.menu(intent.target, from_ai=not ai_first):
                self.say(f"I can't find {intent.target} in the menus.")
        elif intent.action == "shortcut":
            self.run_shortcut(intent.target, from_ai=not ai_first)
        elif intent.action == "open" and text.lower().startswith("run ") and self.find_shortcut(intent.target):
            self.run_shortcut(intent.target, from_ai=not ai_first)   # "run add artwork": a shortcut wins over an app
        elif (intent.action == "open" and intent.fallback and self.on("menus") and len(intent.target.split()) <= 4
                and self.menu(intent.target, from_ai=not ai_first, quiet=True, cutoff=100)):
            pass                                   # exactly a menu item of the app in front: beats a fuzzy app name
        elif intent.action in ("open", "close"):
            app = self.apps.resolve(intent.target)
            if not app and intent.fallback and self.find_shortcut(intent.target):
                self.run_shortcut(intent.target, from_ai=not ai_first)   # just its name
            elif (not app and intent.fallback and self.on("menus") and len(intent.target.split()) <= 4
                    and self.menu(intent.target, from_ai=not ai_first, quiet=True)):
                pass                               # "export media": a menu item of the app in front
            elif not app and intent.fallback and self.on("ai") and not ai_tried:
                self.ask_ai(text)                  # not a command we know: let the AI try
            elif not app:
                self.say(f"I can't find {intent.target}")
            elif intent.action == "open":
                self.last_app = app
                self.say(f"Opening {app}")
                running = m.running_apps()
                m.open_app(app)
                if app not in running:
                    self.undoable(f"Closing {app} again.", lambda: m.quit_app(app))
            else:
                self.last_app = app
                self.say(f"Closing {app}")
                running = m.running_apps()
                m.quit_app(app)
                if app in running:
                    self.undoable(f"Opening {app} again.", lambda: m.open_app(app))
        elif intent.action == "custom":
            c = self.commands[intent.target]
            if c.get("say"):
                self.say(c["say"])
            placed = {}                            # {"Adobe Photoshop 2026": 1}: its window goes to screen 1
            running, opened = m.running_apps() if c.get("open") else [], []
            for name in c.get("open", []):
                app = self.apps.resolve(name)
                if app:
                    m.open_app(app)
                    opened += [app] if app not in running else []
                    if name in c.get("screens", {}):
                        placed[app] = c["screens"][name]
            m.place_windows(placed)                # after opening: it waits for each window to appear
            if opened:
                self.undoable(f"Closing {', '.join(opened)}.", lambda: m.quit_apps(opened))
            for name in c.get("shortcuts", []):
                if self.on("shortcuts"):
                    m.run_shortcut(name)
            if c.get("run"):
                m.run_shell(c["run"])
        elif intent.action == "remind":
            self.add_reminder(intent.target)
        elif intent.action == "reminders_list":
            items = self.reminders.upcoming()
            if not items:
                self.say("You have no reminders.")
            for r in items[:5]:
                self.say(f"{r.message}, in {describe(r.due - time.time())}.")
        elif intent.action == "reminders_clear":
            n = self.reminders.clear()
            self.say(f"Cleared {n} reminder{'s' * (n != 1)}." if n else "You have no reminders.")
        elif intent.action == "goodnight":
            self.goodnight(confirm=False)
        elif intent.action in skills.BY_ACTION:     # weather, music, volume… (mini/skills/)
            skills.BY_ACTION[intent.action].handle(self, intent)
        elif intent.action == "sleep":
            self.say("Screen off.")
            m.display_sleep()
        elif intent.action == "lock":
            m.lock()
        elif intent.action == "traffic":
            self.traffic(intent.target)
        elif intent.action == "near":
            self.nearest(intent.target)
        elif intent.action == "project":
            self.new_project(intent.target)
        elif intent.action == "ask":
            if ai_tried or not intent.target:     # the AI already had its go
                self.say(self.cfg["assistant"]["not_understood"] if intent.target else "What's your question?")
            else:
                self.ask_ai(intent.target)
        elif intent.action == "undo":
            self.undo()
        elif intent.action == "help":
            self.say(self.summary())
        elif intent.action == "hello":
            self.say("At your service.")
        elif intent.action == "cancel":
            pass
        else:
            self.say(self.cfg["assistant"]["not_understood"])
        return intent

    # ── "undo that" ──
    def undoable(self, said: str, how: Callable[[], None]) -> None:
        """Remember how to take back what was just done (said when it's undone)."""
        self.undo_list = [*self.undo_list[-4:], (said, how, time.time())]

    def undo(self) -> None:
        """Takes back the last thing, if it was in the last 10 minutes (older is surprising)."""
        self.undo_list = [u for u in self.undo_list if time.time() - u[2] < 600]
        if not self.undo_list:
            return self.say("There's nothing I can undo.")
        said, how, _ = self.undo_list.pop()
        self.say(said)
        how()

    # ── "what can you do?" ──
    def summary(self) -> str:
        """Short enough to listen to: the six most useful things that are on, then your modes."""
        top = ("apps", "reminders", "spotify", "weather", "menus", "ai", "maps", "volume", "time")
        can = [HELP[f][2] for f in top if self.on(f)][:6]
        if not can:
            return "Not much right now: my features are off in Settings."
        modes = f" Your modes: {', '.join(self.commands)}." if self.commands else ""
        return f"I can {', '.join(can[:-1])} and {can[-1]}, and more.{modes} The full list is in the panel, under Commands."

    def command_list(self) -> list[dict]:
        """For the panel's Commands page: everything you can say, per feature."""
        out = [{"feature": f, "label": label, "on": self.on(f), "examples": examples}
               for f, (label, _, _, examples) in HELP.items()]
        if self.commands:
            out.insert(0, {"feature": "", "label": "Your modes", "on": True,
                           "examples": [f"{n} mode" for n in self.commands]})
        out.append({"feature": "", "label": "Mini itself", "on": True,
                    "examples": ["what can you do", "undo that", "never mind", "yes (to confirm)"]})
        return out

    # ── control inside apps ──
    def find_shortcut(self, name: str) -> str | None:
        return menus.find_shortcut(name, self.shortcuts) if self.on("shortcuts") else None

    def run_shortcut(self, name: str, from_ai: bool = False) -> None:
        """A shortcut can do anything (send a message…), so one the AI picked asks "yes?" first."""
        found = self.find_shortcut(name)
        if not found:
            return self.say(f"I can't find a shortcut called {name}.")
        if from_ai:
            self.ask_yes(lambda: self.mac.run_shortcut(found), f"Run your shortcut {found}?")
            return
        self.say(f"Running {found}.")
        self.mac.run_shortcut(found)

    def ask_yes(self, action, question: str) -> None:
        self.pending_confirm, self.last_answer = (action, time.time()), None   # "yes" is for this now
        self.say(f"{question} Say yes to confirm.")

    def menu(self, spoken: str, from_ai: bool = False, quiet: bool = False, cutoff: float = 80,
             within: list[list[str]] | None = None) -> bool:
        """Click the menu item of the app in front that `spoken` means. False if there's none.
        Risky items (delete, quit, send…) ask "yes?" first, unless you said their exact name.
        A submenu's name ("export") lists its items and listens for which one (`within`)."""
        try:
            app, items = menus.front_menus(ask=not quiet)
            items = within or items
        except RuntimeError as e:
            print(f"  (menus: {e})")
            if not quiet:
                self.say(str(e))
                if "Accessibility" in str(e):
                    self.mac.open_path("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")
            return not quiet
        path = menus.find(spoken, items, cutoff)
        if not path:
            return False
        if path not in items:                      # a submenu
            choices = menus.inside(path, items)
            if len(choices) > 1:
                names = [c[-1].rstrip(".…") for c in choices[:6]]
                self.menu_choice = (choices, time.time())
                self.say(f"{path[-1]}: {', '.join(names)}. Which one?")
                return True
            path = choices[0]
        exact = normalize(spoken) in (normalize(path[-1]), normalize(" ".join(path)), normalize(" ".join(path[1:])))
        if menus.risky(path) and (from_ai or not exact):
            self.ask_yes(lambda: self.click_menu(path), f"{menus.spoken(path)}, in {app}?")
            return True
        self.click_menu(path)
        return True

    def menu_sentences(self) -> list[str]:
        """The front app's menu items as sentences the speech grammar should know right now:
        "quick export as png", "click quick export as png", and submenu names ("export")."""
        if not self.on("menus"):
            return []
        try:
            items = menus.front_menus()[1]
        except RuntimeError:
            return []
        names = {normalize(n) for path in items for n in path[1:]}
        # Also the start of long names: "quick export" for "Quick Export as PNG".
        names |= {" ".join(n.split()[:k]) for n in names for k in (2, 3) if len(n.split()) > k}
        return [s for n in names if 0 < len(n.split()) <= 5 for s in (n, f"click {n}")]

    def click_menu(self, path: list[str]) -> None:
        print(f"  menu: {' > '.join(path)}")
        if self.mac.dry_run:
            return
        try:
            menus.click(path)
        except RuntimeError as e:
            self.say(str(e))

    # ── AI ──
    def ai_command_ok(self, command: str) -> bool:
        """Only commands you could say yourself, and never goodnight or your `run` commands."""
        intent = parse(command, self.phrases)
        if intent.action in (*LOCAL_ONLY, "unknown", "ask", "talk", "hello") or not self.on(FEATURE.get(intent.action)):
            return False
        if intent.action == "custom":
            return "run" not in self.commands[intent.target]
        if intent.action in ("open", "close"):
            return not intent.fallback and self.apps.resolve(intent.target) is not None
        if intent.action == "remind":
            return parse_reminder(command) is not None
        if intent.action == "shortcut":
            return self.find_shortcut(intent.target) is not None
        if intent.action == "menu":                # only items that really exist (risky ones still ask "yes?")
            try:
                return menus.find(intent.target, menus.front_menus()[1], cutoff=95) is not None
            except RuntimeError:
                return False
        return True

    def ai_prompt(self, text: str = "") -> str:
        """The full prompt for a one-off AI request. To save tokens, only the apps and menu items
        that look like what was said go along (not all 100 apps and 300 menu items)."""
        custom = [n for n, c in self.commands.items() if "run" not in c]
        name = self.cfg["assistant"]["name"]
        return (f"You are {name}, a voice assistant on a Mac. The user's words come from speech recognition "
                "and may be misheard; guess what they meant. Reply with JSON only: "
                '{"command": "...", "answer": "..."}.\n'
                "If they want something done that is in the command list, put it in \"command\" exactly as "
                "written there (fill in <app>, <time>, <message>) and leave \"answer\" empty. Otherwise leave "
                f"\"command\" empty and put a reply in \"answer\": {self.answer_size()[0]}, written to be "
                "spoken aloud (no lists, markdown or emoji). If you don't know, say so briefly. "
                "Only if you really can't tell what they want, ask one short question back, ending "
                "with a question mark (the user can answer it). If the words are garbled or clearly not meant for you (background talk, TV), "
                "leave both empty.\n\n"
                f"Commands: {AI_COMMANDS}, {', '.join(f'{c} mode' for c in custom)}, open <app>, close <app>, "
                "remind me in <number> minutes to <message>, remind me at <time> to <message>, "
                "new project <name>, how long to work, how long to get home, nearest <kind of place>.\n"
                f"Apps: {', '.join(relevant(text, self.apps.apps, 12))}." + self.ai_app_context(text)
                + self.personal(text))

    def personal(self, text: str = "") -> str:
        """What the AI should know about you and what just happened, so "close it" and "what
        should I cook" fit: what the skills that are on add (memory, news), and the last app."""
        out = "".join(s.prompt(self, text) for s in self.skills_on("prompt"))
        if self.last_app:
            out += f"\nThe last app the user opened or closed: {self.last_app} (\"it\" may mean that)."
        return out

    def ai_app_context(self, text: str = "") -> str:
        """Your shortcuts and the menus of the app in front, so the AI can act inside apps."""
        out = ""
        if self.shortcuts and self.on("shortcuts"):
            out += f"\nShortcuts (command: run shortcut <name>): {', '.join(self.shortcuts)}."
        if self.on("menus"):
            try:
                app, items = menus.front_menus()
                paths = relevant(text, [" > ".join(i) for i in items], 25)
                out += f"\nThe app in front is {app}." + (
                    f" Menu items that may fit (command: click <menu> > <item>): {'; '.join(paths)}." if paths else "")
            except RuntimeError:
                pass
        return out

    def ask_ai(self, text: str, offline_ok: bool = False) -> bool:
        """The AI answers or picks a command. With `offline_ok`, returns False (and says nothing)
        when no AI could be reached or it made nothing of it, so the caller handles it locally."""
        if not self.on("ai"):
            self.say(self.cfg["assistant"]["not_understood"])
            return True
        if self.recent and "heard" in self.recent[-1]:
            self.recent[-1]["action"] = "ai"        # the panel shows "Asked AI"
            self.save_state(recent=list(self.recent))
        asked = text
        if self.ai_question and time.time() - self.ai_question[2] < 60:   # the answer to its question
            asked = f'(Earlier the user said "{self.ai_question[0]}" and you asked "{self.ai_question[1]}".) {text}'
        elif self.last_answer and time.time() - self.last_answer[2] < 60:   # a follow-up question
            asked = f'(Earlier the user said "{self.last_answer[0]}" and you answered "{self.last_answer[1]}".) {text}'
        self.ai_question = self.last_answer = None
        reply, spoken = self.ask_spoken(self.ai_prompt(asked), asked, self.answer_size()[1])
        if reply is None and spoken:
            return True
        if reply is None:
            if offline_ok:
                return False
            self.say("Sorry, I couldn't reach the AI.")
            return True
        print(f"  AI: {reply}")
        if reply["command"] and self.ai_command_ok(reply["command"]):
            self.handle_unlocked(reply["command"])
        elif reply["answer"]:
            if not spoken:
                self.say(reply["answer"])
            if reply["answer"].rstrip().endswith("?"):    # it asked something: voice listens for the answer
                self.ai_question = (text, reply["answer"], time.time())
            else:                                         # you may ask on about it, no wake word
                self.last_answer = (text, reply["answer"], time.time())
        elif offline_ok:
            return False
        elif reply["command"]:       # a command it may not run (goodnight) or that doesn't exist
            self.say(self.cfg["assistant"]["not_understood"])
        else:                        # the AI thinks it wasn't meant for us (talk in the room, a call): stay quiet
            print("  (AI: not meant for me, staying quiet)")
        return True

    def ask_spoken(self, system: str, text, max_tokens: int = 300) -> tuple[dict | None, bool]:
        """ai.ask, speaking the answer sentence by sentence while the AI is still writing it.
        Returns (reply, spoken): spoken = the answer has been said already."""
        feed, out = ai.AnswerFeed(), {}

        def work():
            try:
                out["reply"] = ai.ask(self.cfg.get("ai", {}), system, text, max_tokens=max_tokens,
                                      on_usage=self.count_ai, on_answer=feed.update)
            finally:
                feed.close()
        self.lap("ai")
        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        wait = threading.Timer(3.0, self.say, ["One moment."])   # only if the answer takes a while
        wait.start()
        feed.started.wait()
        wait.cancel()
        if feed.streamed():
            self.lap("ai_first")
            self.say(feed.sentences())
        worker.join()
        self.lap("ai_done")
        return out.get("reply"), feed.streamed()

    # ── conversation ("let's talk") ──
    def talking(self) -> bool:
        if self.talk and time.time() - self.talk["last"] > TALK_IDLE:
            self.talk = None                       # idle too long: forget it
        return self.talk is not None

    def converse(self, text: str, intent: Intent) -> bool:
        """Starts, ends or continues the conversation. False: a real command ("pause the music"),
        handled as usual without the AI; the conversation goes on after it."""
        if intent.action == "talk":
            if not self.on("ai"):
                self.say("Talking needs the AI. Turn it on in the panel, under Settings, AI.")
                return True
            self.talk = {"history": [], "summary": "", "last": time.time()}
            self.say("Sure. What's on your mind?")
            return True
        if intent.action == "cancel" or normalize(text) in TALK_END:
            self.talk = None
            self.say("Okay, talk later.")
            return True
        self.talk["last"] = time.time()
        if intent.action not in ("unknown", "ask", "hello") and not intent.fallback:
            return False
        self.chat(intent.target if intent.action == "ask" and intent.target else text)
        return True

    def answer_size(self) -> tuple[str, int, int]:
        """[ai] answer_length: what the AI is told, and the token caps for a question and a conversation turn."""
        return ANSWER_LENGTH.get(self.cfg.get("ai", {}).get("answer_length", "normal"), ANSWER_LENGTH["normal"])

    def talk_prompt(self) -> str:
        """Short on purpose: no command list. If the AI wants to act, chat() asks again with it."""
        name = self.cfg["assistant"]["name"]
        prompt = (f"You are {name}, a voice assistant on a Mac, in a spoken conversation. The user's words come "
                  "from speech recognition and may be misheard; guess what they meant. Reply with JSON only: "
                  '{"command": "", "answer": "..."}. "answer": ' + self.answer_size()[0] + ", written to be spoken "
                  "aloud (no lists, markdown or emoji). If they want something done on the Mac (an app, music, "
                  'a reminder, a menu item), put it in "command" in a few plain words, like "pause the music", '
                  'and leave "answer" empty. If the words are garbled or not meant for you, leave both empty.')
        if self.talk and self.talk["summary"]:
            prompt += f" Earlier they asked: {self.talk['summary']}."
        return prompt + self.personal()

    def trim_talk(self) -> None:
        """Keep the last few messages word for word; older questions become a one-line summary
        (no extra AI call). The history always starts with the user, as Claude requires."""
        t = self.talk
        h = t["history"]
        while len(h) > 1 and (len(h) > TALK_KEEP or sum(len(m["content"]) for m in h) > TALK_CHARS
                              or h[0]["role"] != "user"):
            old = h.pop(0)
            if old["role"] == "user":
                t["summary"] = f"{t['summary']}; {old['content']}".strip("; ")[-TALK_SUMMARY:]

    def chat(self, text: str) -> None:
        """One conversation turn: the short prompt plus the small history."""
        if self.recent and "heard" in self.recent[-1]:
            self.recent[-1]["action"] = "ai"        # the panel shows "Asked AI"
        t = self.talk
        t["history"].append({"role": "user", "content": text})
        self.trim_talk()
        reply, spoken = self.ask_spoken(self.talk_prompt(), t["history"], self.answer_size()[2])
        t["last"] = time.time()
        if reply is None:
            self.talk = None
            self.say("Sorry, I couldn't reach the AI, so I can't talk right now.")
            return
        print(f"  AI (talk, {len(self.talk_prompt()) + sum(len(m['content']) for m in t['history'])} chars sent): {reply}")
        if reply["command"] and self.ai_command_ok(reply["command"]):
            t["history"].append({"role": "assistant", "content": f"(did: {reply['command']})"})
            self.handle_unlocked(reply["command"])
        elif reply["command"]:                     # wants to act, but not in words Mini knows:
            t["history"].pop()                     # ask once more with the full command list
            self.ask_ai(text)
        elif reply["answer"]:
            t["history"].append({"role": "assistant", "content": reply["answer"]})
            if not spoken:
                self.say(reply["answer"])
        else:
            t["history"].pop()
            self.say(self.cfg["assistant"]["not_understood"])

    def start_background(self) -> None:
        """Time-based checks and the HTTP endpoint, if their features are on."""
        if any(self.on(f) for f in ("reminders", "schedule", "exports", "disk", "wake")) or self.skills_on("tick"):
            threading.Thread(target=self.background_loop, daemon=True).start()
        if self.on("http"):
            h = self.cfg.get("http", {})
            host, port = h.get("host", "127.0.0.1"), h.get("port", 8765)
            try:
                server.start(self, host, port, h.get("token", ""))
                print(f"HTTP: POST http://{server.client_host(host)}:{port}/do")
            except OSError as e:            # e.g. Mini already running and using the port
                print(f"HTTP endpoint not started ({e.strerror}).")

    # ── reminders ──
    def add_reminder(self, text: str) -> None:
        r = parse_reminder(text)
        if not r:
            self.say("When should I remind you? For example: in twenty minutes, or at five pm.")
            return
        self.reminders.add(r)
        due = datetime.fromtimestamp(r.due)
        if r.due - time.time() < 3 * 3600:
            when = f"in {describe(r.due - time.time())}"
        else:
            when = f"at {due:%-H:%M}" + (" tomorrow" if due.date() != datetime.now().date() else "")
        self.say(f"OK, I'll remind you {when}.")
        if self.cfg.get("reminders", {}).get("also_apple_reminders", False):
            self.mac.add_apple_reminder(r.message, r.due - time.time())

    def ring(self, title: str, message: str, spoken: str, sound: bool = True) -> None:
        """Get your attention: wake the screen, notification, sound, then speak."""
        cfg = self.cfg.get("reminders", {})
        print(f"⏰ {title}: {message}")
        if self.quiet_now():                     # quiet hours: only the notification
            if cfg.get("notification", True):
                self.mac.notify(title, message)
            return print("  (quiet hours: not spoken)")
        self.mac.wake_display()
        self.unmute_after_goodnight()
        if cfg.get("notification", True):
            self.mac.notify(title, message)
        for _ in range(int(cfg.get("repeat_sound", 2)) if sound else 0):
            self.mac.play(ROOT / cfg.get("sound", "sounds/reminder.wav"), wait=True)
        self.say(spoken)

    def quiet_now(self, now: datetime | None = None) -> bool:
        """Inside [quiet] from-to ("23:00" to "08:00" spans midnight)? Off when either is empty."""
        q = self.cfg.get("quiet", {})
        try:
            start, end = (datetime.strptime(q.get(k) or "", "%H:%M").time() for k in ("from", "to"))
        except ValueError:
            return False
        t = (now or datetime.now()).time()
        return start <= t < end if start <= end else (t >= start or t < end)

    def background_loop(self) -> None:
        """One light thread for everything time-based: reminders, schedule, exports, disk space."""
        exports = None
        if self.on("exports"):
            e = self.cfg.get("exports", {})
            exports = ExportWatcher(e.get("folders", []), e.get("settle_seconds", 10))
        fired: set = set()
        self.next_disk_check = self.next_call_check = 0.0
        while True:
            try:
                self.background_tick(exports, fired)
            except Exception:                  # one bad export folder or schedule entry must not stop reminders
                import traceback
                traceback.print_exc()
            time.sleep(1)

    def background_tick(self, exports, fired: set) -> None:
        """One second of the background thread: reminders, schedule, exports, disk."""
        now = time.time()
        if self.on("reminders"):
            for r in self.reminders.due():
                try:
                    self.ring("Reminder", r.message, f"Reminder: {r.message}")
                finally:                         # rung (or failed: its notification went first): never twice
                    self.reminders.remove(r.id)
        if self.on("schedule"):
            for e in due_entries(self.cfg.get("schedule", []), datetime.now(), fired):
                if e.get("say"):
                    self.ring("Mini", e["say"], e["say"])
                if e.get("do"):
                    self.handle(e["do"])
        if exports:
            for f in exports.poll(now):
                self.ring("Export done", f.name, f"Your export {spoken_name(f)} is done.", sound=False)
        if self.watch_calls() and now >= self.next_call_check:
            self.next_call_check = now + 3
            self.check_call()
        if self.on("disk") and now >= self.next_disk_check:
            self.next_disk_check = now + 600
            self.check_disk()
        for s in self.skills_on("tick"):
            try:
                s.tick(self, now)
            except Exception:              # one skill going wrong must not stop the others (reminders)
                import traceback
                traceback.print_exc()

    # ── calls ──
    def watch_calls(self) -> bool:
        return self.on("wake") and self.q is not None and self.cfg.get("wake", {}).get("pause_in_calls", True)

    def check_call(self) -> None:
        """A call app using the mic (ui/Calls.swift): the wake word rests until it hangs up, so
        talk in a call can't wake Mini. Claps and reminders keep working."""
        try:
            app = helpers.run("calls", timeout=5)["app"]
        except (RuntimeError, OSError, subprocess.TimeoutExpired, KeyError, TypeError) as e:
            print(f"  (call check: {e})")
            self.next_call_check = time.time() + 300     # e.g. no Xcode tools: don't retry every 3 s
            return
        if not app:
            self.call_ignored = ""                        # it let go of the mic: a next call counts again
        if app == self.call_ignored:                      # you said you're not in a call (menu bar)
            app = ""
        # Into a call only after two readings in a row (an app can grab the mic for a moment); out at once
        seen, self.call_seen = self.call_seen, app
        if app and app != seen:
            return
        if app != self.in_call:
            print(f"📞 in a call ({app}): wake word paused" if app else "📞 call ended: wake word on")
            self.in_call = app

    def ignore_call(self) -> None:
        """"Not in a call" (menu bar): e.g. WhatsApp keeping the mic open with no call. Until that
        app lets go of the mic, it doesn't pause the wake word."""
        if self.in_call:
            print(f"📞 not a call ({self.in_call}): wake word on")
            self.call_ignored, self.in_call = self.in_call, ""

    # ── disk space ──
    def free_gb(self) -> float:
        """Free space in GB (one decimal), as Finder counts it: including what macOS can clear by itself
        (caches, snapshots). Python's own number is a few GB lower. Cached a minute: the panel polls."""
        if time.time() - self._disk[0] < 60:
            return self._disk[1]
        path = os.path.expanduser(self.cfg.get("disk", {}).get("path", "/"))
        try:
            out = subprocess.run(["osascript", "-l", "JavaScript", "-e", FINDER_FREE, path],
                                 capture_output=True, text=True, timeout=5).stdout
            free = float(out) / 10**9
        except (OSError, ValueError, subprocess.TimeoutExpired):     # not a Mac, or osascript failed
            free = shutil.disk_usage(path).free / 10**9
        self._disk = (time.time(), round(free, 1))
        return self._disk[1]

    def check_disk(self) -> None:
        """Warn at most once a day when free space is below warn_gb (remembered across restarts)."""
        warn = self.cfg.get("disk", {}).get("warn_gb", 20)
        free = self.free_gb()
        today = datetime.now().date().isoformat()
        was_low, self.disk_low = self.disk_low, free < warn      # two low readings (10 minutes apart): not a dip
        if was_low and free < warn and self.state.get("disk_warned_on") != today:
            self.save_state(disk_warned_on=today)
            self.ring("Disk almost full", f"{free:g} GB free", f"Heads up: only {free:g} gigabytes free.", sound=False)
        elif free >= warn + 5 and self.state.get("disk_warned_on"):
            self.save_state(disk_warned_on="")      # space came back: warn again next time it drops

    # ── usage: AI tokens, Apple Maps and weather requests per day (state.json, 30 days) ──
    def count(self, kind: str, provider: str = "", tokens: tuple[int, int] = (0, 0)) -> None:
        with self.state_lock:
            days = self.state.setdefault("usage", {})
            day = days.setdefault(date.today().isoformat(), {})
            if provider:
                used = day.setdefault("ai", {}).setdefault(provider, [0, 0])
                used[0] += tokens[0]
                used[1] += tokens[1]
            else:
                day[kind] = day.get(kind, 0) + 1
            for old in sorted(days)[:-30]:
                del days[old]
        self.save_state()

    def count_ai(self, provider: str, tokens_in: int, tokens_out: int) -> None:
        self.count("ai", provider, (tokens_in, tokens_out))

    def usage(self) -> dict:
        """Per day, newest first, with an estimated cost from [ai.prices] (USD per million tokens)."""
        prices = self.cfg.get("ai", {}).get("prices", {})
        days = []
        for day, d in sorted(self.state.get("usage", {}).items(), reverse=True):
            ai_used = d.get("ai", {})
            cost = sum(t[0] * prices.get(p, [0, 0])[0] + t[1] * prices.get(p, [0, 0])[1] for p, t in ai_used.items()) / 1e6
            days.append({"day": day, "ai": ai_used, "maps": d.get("maps", 0), "weather": d.get("weather", 0),
                         "cost": round(cost, 4)})
        return {"days": days, "cost_30d": round(sum(d["cost"] for d in days), 4)}

    def remember(self, entry: dict) -> None:
        """Recent activity for the panel, kept across restarts like the chart."""
        if self.talk:
            entry["talk"] = True                   # shown in the panel, never written to disk
        self.recent.append(entry)
        self.save_state(recent=[e for e in self.recent if not e.get("talk")])

    def save_state(self, **changes) -> None:
        with self.state_lock:                       # voice, panel and reminders may save at once
            self.state.update(changes)
            tmp = self.state_path.with_suffix(".tmp")   # write then swap: a crash can't leave half a file
            tmp.write_text(json.dumps(self.state))
            tmp.replace(self.state_path)

    # ── Apple Maps (maps.py) ──
    def traffic(self, where: str) -> None:
        places = self.cfg.get("places", {})
        if not places.get(where):
            return self.say(f"I don't know where {where} is. Add it in Settings, under Places.")
        start = places.get("work") if where == "home" else places.get("home")
        if not start:
            return self.say(f"Add your {'work' if where == 'home' else 'home'} address in Settings first.")
        try:
            self.count("maps")
            r = maps.eta(start, places[where])
        except (RuntimeError, OSError) as e:
            return self.say(f"I couldn't check the traffic: {e}.")
        self.say(maps.traffic_sentence("Getting home" if where == "home" else f"Getting to {where}", r))

    def suggest_places(self, typed: str, near: str = "") -> list[str]:
        """For the panel's address fields: Apple's suggestions while you type (what you typed goes to Apple)."""
        typed, near = typed.strip()[:100], near.strip()[:150]
        if len(typed) < 3 or not self.on("maps"):
            return []
        try:
            self.count("maps")
            return maps.suggest(typed, near)
        except (RuntimeError, OSError) as e:
            print(f"  (address suggestions: {e})")
            return []

    def nearest(self, what: str) -> None:
        home = self.cfg.get("places", {}).get("home")
        if not home:
            return self.say("Add your home address in Settings first, so I know where to look.")
        try:
            self.count("maps")
            found = maps.nearby(what, home)
        except (RuntimeError, OSError) as e:
            return self.say(f"I couldn't search the map: {e}.")
        if not found:
            return self.say(f"I couldn't find a {what} within 10 kilometres.")
        first = found[0]
        where = f", on {first['address']}" if first["address"] else ""
        also = f" There's also {found[1]['name']}, {maps.distance(found[1]['km'])} away." if len(found) > 1 else ""
        self.say(f"The nearest {what} is {first['name']}, {maps.distance(first['km'])} away{where}.{also}")

    # ── projects ──
    def new_project(self, name: str) -> None:
        p = self.cfg.get("projects", {})
        if not name:
            self.say("Say the name too, like: new project retro mac.")
            return
        try:
            path, created = create_project(p.get("root", "~/Movies/Projects"), name,
                                           p.get("folders", ["footage", "audio", "graphics", "exports"]),
                                           p.get("template", ""))
        except (ValueError, OSError) as e:
            print(f"  project failed: {e}")
            self.say("I couldn't create that project.")
            return
        self.say(f"Project {path.stem} is ready." if created else f"Project {path.stem} already exists. Opening it.")
        self.mac.open_path(path)

    # ── goodnight ──
    def goodnight(self, confirm: bool = True) -> None:
        g = self.cfg.get("goodnight", {})
        grace = g.get("grace_seconds", 5)
        if confirm and grace and self.q is not None:
            self.mac.play(ROOT / g.get("sound", "sounds/goodnight.wav"), wait=True)
            self.say(f"Goodnight in {grace} seconds. Clap twice to cancel.")
            if self._wait_for_cancel(grace):
                self.say("Cancelled.")
                return
        self.say(g.get("say", "Goodnight."))
        keep = {k.lower() for k in g.get("keep_open", [])} | {"finder", "terminal", "python", "iterm2"}
        if g.get("quit_apps", True):
            self.mac.quit_apps([a for a in self.mac.running_apps() if a.lower() not in keep])
        if g.get("mute", True):
            self.mac.volume("mute")
            self.muted_by_goodnight = True
        if g.get("screen_off", True):
            time.sleep(1)
            self.mac.display_sleep()

    def _wait_for_cancel(self, seconds: float) -> bool:
        with self.q.mutex:
            self.q.queue.clear()
        self.detector.reset()
        self.detector.quiet_until = 0
        end = time.time() + seconds + self.detector.max_gap  # a double clap is only reported max_gap after it
        while time.time() < end:
            try:
                block = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            if self.detector.feed(block[:, 0]) in ("double", "triple"):
                return True
        return False

    def welcome_if_idle(self) -> None:
        w = self.cfg.get("welcome", {})
        idle = time.time() - self.last_active > w.get("idle_minutes", 30) * 60
        if self.on("welcome") and idle:
            if w.get("sound"):
                self.mac.play(ROOT / w["sound"], wait=True)
            if w.get("greeting", True):
                self.say(self.cfg["assistant"]["greeting"])
            for name in w.get("open_apps", []):
                app = self.apps.resolve(name)
                if app:
                    self.mac.open_app(app)

    def mic(self) -> str | None:
        """[listen] device: part of the mic's name. None = the Mac's default input."""
        return self.cfg["listen"].get("device") or None

    # ── main loop ──
    def run(self) -> None:
        import sounddevice as sd
        c = self.cfg["clap"]
        # What each clap pattern does: "wake" (screen on + greeting), "listen" (wait for a voice
        # command), any command text, or "" for nothing.
        actions = {"double": c.get("double", "wake"), "triple": c.get("triple", "")}
        self.detector = det = self.clap_detector()
        use_wake = self.on("wake")
        self.q = q = queue.Queue()
        self.loop_thread = threading.current_thread()
        self.mic_name = sd.query_devices(self.mic(), "input")["name"]
        if use_wake or "listen" in actions.values():   # the speech model only loads if needed
            listen = self.cfg["listen"]
            self.voice = Voice(ROOT / listen["model_path"], self.wake_phrase, listen["max_seconds"], q,
                               self.apps.spoken_names(), self.phrases, listen.get("use_grammar", True),
                               self.on("reminders"), self.on("projects"), use_wake,
                               [f"{s} {normalize(n)}" for n in self.shortcuts for s in ("run", "shortcut", "run shortcut")])
        if self.voice:
            self.voice.min_conf = self.cfg.get("wake", {}).get("min_confidence", 0.9)
            self.voice.apple = self.cfg["listen"].get("free_speech") == "apple"
        wake_rec = self.voice.new_wake() if use_wake else None
        utterance: list[bytes] = []                   # audio since the wake recognizer's last result
        fed = 0                                       # blocks given to wake_rec since its last Reset()
        self.mac.keep_awake(os.getpid())
        self.start_background()
        if use_wake:                                  # make the replies now, so they play at once
            threading.Thread(target=lambda: [self.mac.render(r) for r in self.replies()], daemon=True).start()

        def callback(indata, frames, t, status):
            q.put(indata.copy())

        name = self.cfg["assistant"]["name"]
        wake = f'"{self.wake_phrase}, ..." = command   ' if use_wake else ""
        print(f"{name} is ready.  {wake}👏👏 = {actions['double'] or 'off'}   "
              f"👏👏👏 = {actions['triple'] or 'off'}   (Ctrl+C to stop)")
        while True:
            if self.paused and not self.ptt.is_set():   # mic closed: macOS's orange mic dot goes away too
                time.sleep(0.1)
                continue
            with sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16",
                                callback=callback, device=self.mic()):
                self.live.update(listening=True, mic=self.mic_name)
                while not self.paused or self.ptt.is_set():
                    block = q.get()
                    if self.ptt.is_set():               # push to talk: works in a call and when paused too
                        self.safely(self.push_to_talk, [bytes(block)])
                        self.last_active = time.time()
                        with q.mutex:
                            q.queue.clear()
                        if wake_rec:
                            wake_rec.Reset()
                            utterance, fed = [], 0
                        det.reset()
                        continue
                    event = det.feed(block[:, 0])
                    self.watch(block, det)
                    action = actions.get(event)
                    if self.in_call and not action:
                        continue                              # in a call: claps only
                    if wake_rec and not action:
                        # Stage 1: a tiny recognizer that only knows the wake phrase (cheap to run all day).
                        utterance.append(bytes(block))
                        fed += 1
                        if not wake_rec.AcceptWaveform(utterance[-1]):
                            del utterance[:-300]              # keep at most ~10 s
                            continue
                        result = json.loads(wake_rec.Result())
                        audio, utterance = utterance, []
                        self.watch_wake(result)
                        start = self.voice.wake_start(result)
                        if start is None:
                            continue
                        # Keep only audio from the wake phrase on: what was said before it is none of
                        # our business (and must never reach an online AI).
                        first = fed - len(audio)                  # block number of audio[0]
                        audio = audio[max(0, int(start * RATE / BLOCK) - first - 3):]
                        print(f"🗣  {self.wake_phrase}!")
                        self.mac.wake_display()
                        self.unmute_after_goodnight()
                        self.safely(self.voice_command, audio, self.voice.said_more(result))
                    elif not action:
                        continue
                    else:
                        print(f"👏 {event} clap -> {action}")
                        if parse(action, self.phrases).action == "goodnight" and self.on("goodnight"):
                            self.goodnight(confirm=True)   # a clap can be an accident, so give a countdown
                        else:
                            self.mac.wake_display()
                            self.unmute_after_goodnight()
                            self.welcome_if_idle()
                            if action == "listen":
                                self.safely(self.voice_command, [])
                            elif action != "wake":
                                self.safely(self.handle, action)
                    self.last_active = time.time()
                    with q.mutex:                          # drop audio recorded while we were talking
                        q.queue.clear()
                    if wake_rec:
                        wake_rec.Reset()
                        utterance, fed = [], 0
                    det.reset()
                    det.quiet_until = det.t + c["cooldown"]  # don't hear our own voice's echo as claps
            self.live["listening"] = False
            with q.mutex:                      # paused: start fresh when the mic comes back
                q.queue.clear()
            if wake_rec:
                wake_rec.Reset()
                utterance, fed = [], 0
            det.reset()

    def watch(self, block, det: ClapDetector) -> None:
        """Cheap per-block bookkeeping for health.py and the panel's setup."""
        peak = int(abs(block).max())
        if peak:
            self.mic_alive = time.time()
        self.live["level"] = peak / 32768
        if det.last_sound:                       # a loud sound ended: was it a clap? (like --calibrate)
            loud, ms, sharp, ok = det.last_sound
            self.live["sound"] = {"loud": float(loud), "ms": int(ms), "sharp": float(sharp), "clap": bool(ok), "t": time.time()}
            det.last_sound = None

    def watch_wake(self, result: dict) -> None:
        """The wake phrase and how sure the recognizer was, for the panel's wake word test."""
        words = result.get("result", [])
        wake = self.wake_phrase.split()
        for i in range(len(words) - len(wake) + 1):
            if [w["word"] for w in words[i:i + len(wake)]] == wake:
                conf = min(w.get("conf", 1) for w in words[i:i + len(wake)])
                self.live["wake"] = {"heard": self.wake_phrase, "conf": round(conf, 2), "t": time.time()}

    def clap_detector(self) -> ClapDetector:
        c = self.cfg["clap"]
        return ClapDetector(RATE, BLOCK, c["threshold"], c["min_gap"], c["max_gap"], c["max_clap_length"],
                            c["cooldown"], c.get("min_sharpness", 0.3))

    def safely(self, fn, *args) -> None:
        """One command going wrong shouldn't stop Mini listening."""
        try:
            fn(*args)
        except Exception:
            import traceback
            traceback.print_exc()
            self.say("Sorry, something went wrong.")

    def replies(self) -> list[str]:
        owner = self.cfg["assistant"].get("owner") or "sir"
        return [r.replace("{owner}", owner) for r in self.cfg["assistant"].get("replies", ["Yes?"])]

    def voice_command(self, audio: list[bytes], said_more: bool = False) -> None:
        """Stage 2. `audio` is what the wake recognizer heard so far (empty after a clap).
        "hey mini, what time is it" in one go (`said_more`): the command is in it, so just read on.
        It must be a command we know: "hey, many people came…" in normal talk is ignored, quietly.
        (A question for the AI in one go: "hey mini, ask …"; or pause for "Yes?".)
        Only "hey mini": answer ("Yes, sir?"), then listen for the command.
        If nothing usable comes, ask once to say it again and listen once more."""
        self.voice.set_of_the_moment(self.menu_sentences())
        if said_more:
            if text := self.hear(audio, commands_only=True):
                return self.handle_and_follow_up(text)
            print("  (not a command after the wake phrase: probably just talk, ignored)")
            return
        if self.mac.kokoro:          # load the voice while you say the command
            self.mac.kokoro.warm()
        if not said_more:
            with self.speak_lock:
                self.mac.say_quick(random.choice(self.replies()))
            audio = []               # it was only the wake phrase
            with self.q.mutex:       # don't hear ourselves (or the greeting after a clap)
                self.q.queue.clear()
        if text := self.hear(audio):
            return self.handle_and_follow_up(text)
        self.say("Sorry, could you say that again?")
        with self.q.mutex:           # don't hear ourselves
            self.q.queue.clear()
        if text := self.hear([]):
            return self.handle_and_follow_up(text)
        self.say(self.cfg["assistant"]["not_understood"])

    def push_to_talk(self, audio: list[bytes]) -> None:
        """While the shortcut is held, record; on release, it's one command (no wake word)."""
        print("🎙  push to talk")
        self.live["state"] = "listening"
        if self.mac.kokoro:
            self.mac.kokoro.warm()
        end = time.time() + PTT_MAX_SECONDS          # a release that never arrived: stop anyway
        while self.ptt.is_set() and time.time() < end:
            try:
                audio.append(bytes(self.q.get(timeout=0.1)))
            except queue.Empty:
                pass
        self.ptt.clear()
        for _ in range(8):                           # ~0.25 s more: keys are often let go mid-word
            try:
                audio.append(bytes(self.q.get(timeout=0.1)))
            except queue.Empty:
                break
        self.voice.set_of_the_moment(self.menu_sentences())
        if text := self.hear(audio, 0.05):           # it's all recorded: don't wait for more
            return self.handle_and_follow_up(text)
        print("  (push to talk: nothing heard)")

    def handle_and_follow_up(self, text: str) -> None:
        """Run the command; if the AI asked something back, listen for the answer (no wake word
        needed), at most twice in a row. In a conversation, keep listening until silence or "thanks".
        After a plain command, listen [listen] more_seconds for another one ("…and now close it")."""
        self.ai_question = None
        for turn in range(30):
            before = self.ai_question
            if self.voice and self.voice.ended:
                self.timing = {"spoke": self.voice.ended, "waited": self.voice.waited, "heard": time.time()}
            self.cut_in = ""
            started = time.time()
            self.handle(text)
            self.report_timing(text)
            if self.cut_in == "ptt":             # the push-to-talk shortcut over Mini
                return self.push_to_talk([])
            if self.cut_in == "stop":            # you said "stop" over Mini: that's it
                self.ai_question = self.pending_confirm = self.menu_choice = None
                return
            if self.cut_in:                      # "hey mini" over Mini: it stops and listens
                self.ai_question = self.pending_confirm = self.menu_choice = None
                self.mac.hush.clear()
                if not (text := self.hear([])):
                    self.talk = None
                    return
                continue
            if self.pending_confirm or self.menu_choice or self.talk:   # "Delete, Clip? Say yes" / talking
                pass
            elif not self.ai_question or self.ai_question is before or turn >= 2:   # no new question
                self.ai_question = None
                # After an AI answer a follow-up question goes to the AI too (it stays quiet on room
                # talk); after a plain command, only real commands: no AI for stray talk.
                answered = bool(self.last_answer) and self.last_answer[2] >= started   # this turn
                more = self.cfg["listen"].get("answer_seconds", 8) if answered else self.cfg["listen"].get("more_seconds", 5)
                if not more or self.paused:          # paused: the mic was only open for push to talk
                    return
                with self.q.mutex:
                    self.q.queue.clear()
                text = self.hear([], more, commands_only=not answered)
                if not text:
                    return
                continue
            with self.q.mutex:       # don't hear its own question
                self.q.queue.clear()
            text = self.hear([])
            if not text:             # silence ends it all, the conversation too
                self.ai_question = self.pending_confirm = self.menu_choice = self.talk = None
                return
        self.talk = None

    def hear(self, audio: list[bytes], seconds: float = 0, commands_only: bool = False) -> str:
        """Listen for up to `seconds` ([listen] max_seconds); the command, or "" if nothing usable came.
        `commands_only`: words that aren't a command are ignored (not passed on to the AI)."""
        self.live["state"] = "listening"        # the menu bar shows it: you can talk now, no wake word
        try:
            return self._hear(audio, seconds, commands_only)
        finally:
            self.live["state"] = ""

    def _hear(self, audio: list[bytes], seconds: float, commands_only: bool) -> str:
        end = time.time() + (seconds or self.cfg["listen"]["max_seconds"])
        while time.time() < end:
            text, audio = self.voice.listen(audio, end - time.time())
            print(f"  (commands heard {text!r} in {len(audio) * BLOCK / RATE:.1f} s of audio)")
            if text == "[unk]":      # speech, but no command we know: maybe a question for the AI
                free = self.voice.drop_wake(self.voice.finish_sentence(audio, **self.listening_style()))
                print(f"  (free listening heard {free!r})")
                if len(free.split()) >= 2:      # a real command the grammar missed, or a question for the AI
                    # Unknown words may still be a menu item ("export media") or a shortcut name.
                    keep = self.on("ai") or self.on("menus") or self.shortcuts or self.is_command(free)
                    if commands_only:
                        keep = self.is_command(free)
                    return free if keep else ""
                audio = []           # one word or noise (often a scrap of the wake phrase): keep waiting
                continue
            # Reminder messages and project names can be any words, so re-read the audio without
            # the command-only vocabulary to catch "...to call mom".
            action = parse(text, self.phrases).action if text else ""
            if action in FREE_TEXT and self.on(FEATURE[action]) and text not in self.voice.sentences():
                free = self.voice.drop_wake(self.voice.finish_sentence(audio, **self.listening_style())).split()
                print(f"  (free listening heard {' '.join(free)!r})")
                # The command's start ("set a timer for") + the free words after the part that sounds
                # like it ("there's a timer for | five minutes"): skips "hey mini" and anything before.
                head = max((s for s in OPEN_ENDED if text.startswith(s)), key=len, default=text)
                k = max(range(len(free) + 1), key=lambda k: fuzz.ratio(" ".join(free[:k]), head))
                text = " ".join([head, *free[k:]])
            return text
        return ""

    def listening_style(self) -> dict:
        """In a conversation: Apple's recognizer (better with whole sentences; falls back to Vosk)
        and more patience for thinking pauses."""
        talking = bool(self.talk)
        return {"apple": self.voice.apple or talking, "patient": talking}

    def calibrate(self) -> None:
        """Prints every loud sound and why it does or doesn't count as a clap, to tune [clap]."""
        import sounddevice as sd
        c = self.cfg["clap"]
        det = self.clap_detector()
        print(f"Clap, talk and type a bit. threshold = {c['threshold']}, "
              f"min_sharpness = {c.get('min_sharpness', 0.3)}  (Ctrl+C to stop)")
        print(f"Mic: {sd.query_devices(self.mic(), 'input')['name']}\n")
        with sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16", device=self.mic()) as s:
            while True:
                block, _ = s.read(BLOCK)
                event = det.feed(block[:, 0])
                if det.last_sound:
                    peak, ms, sharp, ok = det.last_sound
                    why = ("" if ok else " ← too long" if ms > c["max_clap_length"] * 1000
                           else " ← too dull (voice?)" if sharp < det.min_sharpness else " ← not after quiet")
                    print(f"{'👏 clap ' if ok else '   sound'}  loud {peak:.2f}  {ms:3d} ms  sharpness {sharp:.2f}{why}")
                    det.last_sound = None
                if event:
                    print(f"   => {event.upper()} CLAP")

    def type_mode(self) -> None:
        self.start_background()
        print("Type a command, e.g. 'open premiere pro', 'remind me in 1 minute to stretch',")
        print("'goodnight'. Ctrl+C to quit.")
        while True:
            text = input("> ")
            if text.strip():
                self.handle(text)


def relevant(text: str, names: list[str], limit: int) -> list[str]:
    """The names that share words with `text`, best first: what the AI needs, nothing more.
    No text: all of them (up to `limit` * 4)."""
    if not text:
        return names[:limit * 4]
    hits = process.extract(text.lower(), names, scorer=fuzz.token_set_ratio, processor=str.lower,
                           score_cutoff=60, limit=limit)
    return [h[0] for h in hits]


def mics() -> list[str]:
    try:
        import sounddevice as sd
        return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]
    except Exception:                         # no audio library or no devices (e.g. tests)
        return []


def cli() -> None:
    ap = argparse.ArgumentParser(description="Mini voice assistant")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--type", action="store_true")
    ap.add_argument("--apps", action="store_true")
    ap.add_argument("--mics", action="store_true", help="list microphones")
    ap.add_argument("--dry-run", action="store_true", help="print actions instead of doing them")
    ap.add_argument("--do", metavar="TEXT", help='run one command and exit, e.g. --do "work mode"')
    ap.add_argument("--set-key", metavar="PROVIDER", choices=sorted(ai.ENV_KEYS),
                    help="store an AI API key in the macOS Keychain: claude, openai or deepseek")
    args = ap.parse_args()
    if args.set_key:
        print(f"Paste your {args.set_key} API key when asked (input is hidden). It goes into the macOS "
              "Keychain, not into config.toml.")
        # -w as the last option makes `security` prompt for it itself, so the key never passes through us.
        sys.exit(subprocess.run(["security", "add-generic-password", "-U", "-a", "mini",
                                 "-s", ai.keychain_service(args.set_key), "-w"]).returncode)
    cfg = load_config()
    if args.do and not args.dry_run:
        try:
            print(send(cfg, args.do))       # the running Mini does it (it owns the reminders)
            return
        except urllib.error.HTTPError as e:
            sys.exit(f"Mini said {e.code}: {e.read().decode()}")
        except urllib.error.URLError:
            pass                            # not running: do it ourselves below
    a = Assistant(cfg, dry_run=args.dry_run)
    if args.do:
        a.handle(args.do)
        return
    try:
        if args.apps:
            print("\n".join(a.apps.apps) or "(no apps found)")
        elif args.mics:
            import sounddevice as sd
            print("\n".join(d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0))
        elif args.calibrate:
            a.calibrate()
        elif args.type:
            a.type_mode()
        else:
            a.run()
    except (KeyboardInterrupt, EOFError):
        print("\nBye 👋")


def send(cfg: dict, text: str) -> dict:
    """Send a command to the running Mini over HTTP."""
    h = cfg.get("http", {})
    host = server.client_host(h.get("host", "127.0.0.1"))
    url = f"http://{f'[{host}]' if ':' in host else host}:{h.get('port', 8765)}/do"
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), headers={
        "Content-Type": "application/json", "X-Mini-Token": h.get("token", "")})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


if __name__ == "__main__":
    cli()
