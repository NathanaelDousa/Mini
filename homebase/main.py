"""HOMEBASE — "hey mini, <command>". Clap twice to wake the Mac, three times for goodnight.

  ./run.sh               normal mode
  ./run.sh --calibrate   shows live loudness so you can tune the clap threshold
  ./run.sh --type        type commands instead of speaking (no mic needed)
  ./run.sh --apps        list the apps it found
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request

from rapidfuzz import fuzz
from datetime import datetime
from pathlib import Path

from .actions import IS_MAC, Mac
from .apps import AppIndex
from .clap import ClapDetector
from .commands import Intent, grammar_phrases, normalize, parse, snap
from .reminders import ReminderStore, describe, parse_reminder
from . import ai, server
from .commands import FIXED_PHRASES
from .exports import ExportWatcher, spoken_name
from .projects import create_project
from .schedule import due_entries

ROOT = Path(__file__).resolve().parent.parent
RATE = 16000
BLOCK = 512          # 32 ms per block

# Which [features] switch each built-in intent belongs to. Anything not listed is always on.
FEATURE = {"open": "apps", "close": "apps", "volume": "volume", "time": "time", "sleep": "screen",
           "lock": "screen", "remind": "reminders", "reminders_list": "reminders",
           "reminders_clear": "reminders", "goodnight": "goodnight", "music": "spotify",
           "disk": "disk", "project": "projects", "ask": "ai"}
# Commands whose text can be any words, so the audio is re-read without the command vocabulary.
FREE_TEXT = {"remind", "project", "ask"}


def load_config() -> dict:
    """config.toml, with your own config.local.toml (not in git) on top of it."""
    with open(ROOT / "config.toml", "rb") as f:
        cfg = tomllib.load(f)
    local = ROOT / "config.local.toml"
    if local.exists():
        with open(local, "rb") as f:
            merge(cfg, tomllib.load(f))
    return cfg


def merge(base: dict, extra: dict) -> None:
    """Deep-merge: [features] ai = true in the local file changes only that one setting."""
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            merge(base[k], v)
        else:
            base[k] = v


class Assistant:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.cfg = cfg
        a = cfg["assistant"]
        self.mac = Mac(a["voice"], dry_run or not IS_MAC, a.get("rate", 0), self.piper_model())
        self.apps = AppIndex.from_system(cfg.get("aliases", {}))
        self.commands = cfg.get("commands", {})
        # "work", "work mode" and any extra phrases all trigger [commands.work]
        self.phrases = {normalize(p): name for name, c in self.commands.items()
                        for p in [name, f"{name} mode", *c.get("phrases", [])]}
        self.reminders = ReminderStore(ROOT / "reminders.json")
        self.speak_lock = threading.Lock()
        self.handle_lock = threading.Lock()
        self.last_active = 0.0
        self.q: queue.Queue | None = None
        self.detector: ClapDetector | None = None
        self.muted_by_goodnight = False
        self.disk_warned = False
        self.grammar: list[str] = []
        # Not normalize(): that strips a leading "hey", which is part of the wake phrase.
        self.wake_phrase = " ".join(cfg.get("wake", {}).get("phrase", "hey mini").lower().split())

    def piper_model(self) -> Path | None:
        """tts = "piper" or "auto" (Piper if it was installed with ./install.sh --piper, else `say`)."""
        a = self.cfg["assistant"]
        model = ROOT / a.get("piper_voice", "models/piper/en_US-lessac-medium.onnx")
        tts = a.get("tts", "auto")
        if tts == "piper" and not model.exists():
            print(f"Piper voice not found at {model}. Run ./install.sh --piper. Using the macOS voice.")
        if tts in ("piper", "auto") and model.exists():
            try:
                import piper  # noqa: F401  (only checks that it's installed; the voice loads later)
                return model
            except ImportError:
                if tts == "piper":
                    print("Piper isn't installed. Run ./install.sh --piper. Using the macOS voice.")
        return None

    def on(self, feature: str | None) -> bool:
        return feature is None or self.cfg.get("features", {}).get(feature, True)

    def unmute_after_goodnight(self) -> None:
        """Goodnight mutes the Mac; undo that so the next beep or reminder is heard."""
        if self.muted_by_goodnight:
            self.mac.volume("unmute")
            self.muted_by_goodnight = False

    def say(self, text: str) -> None:
        with self.speak_lock:
            self.mac.say(text)

    # ── what happens on a command ──
    def handle(self, text: str) -> Intent:
        with self.handle_lock:      # voice, typing and HTTP commands can arrive at the same time
            return self._handle(text)

    def handle_unlocked(self, text: str) -> Intent:
        """For a command decided while already inside handle() (the AI's pick)."""
        return self._handle(text)

    def _handle(self, text: str) -> Intent:
        intent = parse(text, self.phrases)
        print(f"  heard: {text!r} -> {intent.action} {intent.target}")
        m = self.mac
        if not self.on(FEATURE.get(intent.action)):
            self.say(self.cfg["assistant"]["not_understood"])
        elif intent.action in ("open", "close"):
            app = self.apps.resolve(intent.target)
            if not app and intent.fallback and self.on("ai"):
                self.ask_ai(text)                  # not a command we know: let the AI try
            elif not app:
                self.say(f"I can't find {intent.target}")
            elif intent.action == "open":
                self.say(f"Opening {app}")
                m.open_app(app)
            else:
                self.say(f"Closing {app}")
                m.quit_app(app)
        elif intent.action == "custom":
            c = self.commands[intent.target]
            if c.get("say"):
                self.say(c["say"])
            for name in c.get("open", []):
                app = self.apps.resolve(name)
                if app:
                    m.open_app(app)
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
        elif intent.action == "volume":
            m.volume(intent.target)
        elif intent.action == "time":
            self.say(datetime.now().strftime("It is %-H:%M"))
        elif intent.action == "sleep":
            self.say("Screen off.")
            m.display_sleep()
        elif intent.action == "lock":
            m.lock()
        elif intent.action == "music":
            now_playing = m.spotify(intent.target)
            if intent.target == "now":
                self.say(f"This is {now_playing}." if now_playing else "Nothing is playing.")
        elif intent.action == "disk":
            self.say(f"You have {self.free_gb()} gigabytes free.")
        elif intent.action == "project":
            self.new_project(intent.target)
        elif intent.action == "ask":
            self.ask_ai(intent.target) if intent.target else self.say("What's your question?")
        elif intent.action == "hello":
            self.say("At your service.")
        elif intent.action == "cancel":
            pass
        else:
            self.say(self.cfg["assistant"]["not_understood"])
        return intent

    # ── AI ──
    def ai_command_ok(self, command: str) -> bool:
        """Only commands you could say yourself, and never goodnight or your `run` commands."""
        intent = parse(command, self.phrases)
        if intent.action in ("goodnight", "unknown", "ask", "cancel") or not self.on(FEATURE.get(intent.action)):
            return False
        if intent.action == "custom":
            return "run" not in self.commands[intent.target]
        if intent.action in ("open", "close"):
            return not intent.fallback and self.apps.resolve(intent.target) is not None
        if intent.action == "remind":
            return parse_reminder(command) is not None
        return True

    def ai_prompt(self) -> str:
        blocked = {"goodnight", "good night", "night mode", "close everything", "shut everything down"}
        fixed = [p for p in FIXED_PHRASES if p not in blocked]
        custom = [n for n, c in self.commands.items() if "run" not in c]
        name = self.cfg["assistant"]["name"]
        return (f"You are {name}, a voice assistant on a Mac. The user's words come from speech recognition "
                "and may be misheard; guess what they meant. Reply with JSON only: "
                '{"command": "...", "answer": "..."}.\n'
                "If they want something done that is in the command list, put it in \"command\" exactly as "
                "written there (fill in <app>, <time>, <message>) and leave \"answer\" empty. Otherwise leave "
                "\"command\" empty and put a reply in \"answer\": at most two short sentences, written to be "
                "spoken aloud (no lists, markdown or emoji). If you don't know, say so briefly. "
                "Never ask a question back: there is no conversation, the user can't reply.\n\n"
                f"Commands: {', '.join(fixed)}, {', '.join(f'{c} mode' for c in custom)}, open <app>, close <app>, "
                "remind me in <number> minutes to <message>, remind me at <time> to <message>, "
                "new project <name>.\n"
                f"Apps: {', '.join(self.apps.apps)}.")

    def ask_ai(self, text: str) -> None:
        if not self.on("ai"):
            return self.say(self.cfg["assistant"]["not_understood"])
        # Say "One moment" only if the answer takes a while.
        wait = threading.Timer(3.0, self.say, ["One moment."])
        wait.start()
        reply = ai.ask(self.cfg.get("ai", {}), self.ai_prompt(), text)
        wait.cancel()
        if reply is None:
            return self.say("Sorry, I couldn't reach the AI.")
        print(f"  AI: {reply}")
        if reply["command"] and self.ai_command_ok(reply["command"]):
            self.handle_unlocked(reply["command"])
        elif reply["answer"]:
            self.say(reply["answer"])
        else:
            self.say(self.cfg["assistant"]["not_understood"])

    def start_background(self) -> None:
        """Time-based checks and the HTTP endpoint, if their features are on."""
        if any(self.on(f) for f in ("reminders", "schedule", "exports", "disk")):
            threading.Thread(target=self.background_loop, daemon=True).start()
        if self.on("http"):
            h = self.cfg.get("http", {})
            host, port = h.get("host", "127.0.0.1"), h.get("port", 8765)
            try:
                server.start(self.handle, host, port, h.get("token", ""))
                print(f"HTTP: POST http://{server.client_host(host)}:{port}/do")
            except OSError as e:            # e.g. HOMEBASE already running and using the port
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
        self.mac.wake_display()
        self.unmute_after_goodnight()
        if cfg.get("notification", True):
            self.mac.notify(title, message)
        for _ in range(int(cfg.get("repeat_sound", 2)) if sound else 0):
            self.mac.play(ROOT / cfg.get("sound", "sounds/reminder.wav"), wait=True)
        self.say(spoken)

    def background_loop(self) -> None:
        """One light thread for everything time-based: reminders, schedule, exports, disk space."""
        exports = None
        if self.on("exports"):
            e = self.cfg.get("exports", {})
            exports = ExportWatcher(e.get("folders", []), e.get("settle_seconds", 10))
        fired: set = set()
        next_disk_check = 0.0
        while True:
            now = time.time()
            if self.on("reminders"):
                for r in self.reminders.pop_due():
                    self.ring("Reminder", r.message, f"Reminder: {r.message}")
            if self.on("schedule"):
                for e in due_entries(self.cfg.get("schedule", []), datetime.now(), fired):
                    if e.get("say"):
                        self.ring("HOMEBASE", e["say"], e["say"])
                    if e.get("do"):
                        self.handle(e["do"])
            if exports:
                for f in exports.poll(now):
                    self.ring("Export done", f.name, f"Your export {spoken_name(f)} is done.", sound=False)
            if self.on("disk") and now >= next_disk_check:
                next_disk_check = now + 600
                self.check_disk()
            time.sleep(1)

    # ── disk space ──
    def free_gb(self) -> int:
        return shutil.disk_usage(os.path.expanduser(self.cfg.get("disk", {}).get("path", "/"))).free // 10**9

    def check_disk(self) -> None:
        """Warn once when free space drops below warn_gb; warn again only after it recovered."""
        warn = self.cfg.get("disk", {}).get("warn_gb", 20)
        free = self.free_gb()
        if free < warn and not self.disk_warned:
            self.disk_warned = True
            self.ring("Disk almost full", f"{free} GB free", f"Heads up: only {free} gigabytes free.", sound=False)
        elif free >= warn + 5:
            self.disk_warned = False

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

    # ── speech recognition ──
    def make_recognizers(self):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        model_path = ROOT / self.cfg["listen"]["model_path"]
        if not model_path.exists():
            sys.exit(f"Speech model not found at {model_path}. Run ./install.sh first.")
        model = Model(str(model_path))
        free = lambda: KaldiRecognizer(model, RATE)
        wake = json.dumps([self.wake_phrase, "[unk]"])
        new_wake = lambda: KaldiRecognizer(model, RATE, wake)
        if self.cfg["listen"].get("use_grammar", True):
            known = lambda phrase: all(w == "[unk]" or model.vosk_model_find_word(w) >= 0
                                       for w in phrase.split())
            names = self.apps.spoken_names()
            unknown = sorted({w for n in names for w in n.split() if not known(w)})
            if unknown:   # brand names the model can't hear: give them a sound-alike in [aliases]
                print(f"Speech model doesn't know: {', '.join(unknown)} (add sound-alike [aliases] if needed)")
            phrases = grammar_phrases(names, list(self.phrases), self.on("reminders"), self.on("projects"))
            phrases = [p for p in dict.fromkeys(phrases) if known(p)]
            self.grammar = [p for p in phrases if "[unk]" not in p]   # for snap()
            # The same sentences after the wake phrase, so "hey mini what time is it" is read in one go.
            woken = [f"{self.wake_phrase} {p}" for p in phrases] if self.on("wake") else []
            grammar = json.dumps(phrases + woken + ["[unk]"])
            return (lambda: KaldiRecognizer(model, RATE, grammar)), free, new_wake
        return free, free, new_wake

    def listen_for_command(self, new_rec, heard: list[bytes] | None = None) -> tuple[str, list[bytes]]:
        """Reads `heard` (audio we already have), then the mic, until a sentence with a command in
        it ends, or max_seconds pass. A sentence that is only the wake phrase keeps it listening."""
        rec = new_rec()
        audio = list(heard or [])
        for chunk in audio:
            if rec.AcceptWaveform(chunk) and (text := self.heard_command(json.loads(rec.Result())["text"])):
                return text, audio
        deadline = time.time() + self.cfg["listen"]["max_seconds"]
        while time.time() < deadline:
            try:
                data = bytes(self.q.get(timeout=0.5))
            except queue.Empty:
                continue
            audio.append(data)
            if rec.AcceptWaveform(data) and (text := self.heard_command(json.loads(rec.Result())["text"])):
                return text, audio
        return self.heard_command(json.loads(rec.FinalResult())["text"]), audio

    def heard_command(self, raw: str) -> str:
        """A recognizer result -> the command, "" (nothing yet: silence or only the wake phrase),
        or "[unk]" (you said something, but not a command HOMEBASE knows)."""
        if text := self.strip_wake(raw):
            text = snap(text, self.grammar)
            # The grammar forces any speech into its own words ("how tall is the eiffel tower" ->
            # "how tool is the"). Only trust it if that's a sentence we know or a real command.
            if text in self.grammar or not parse(text, self.phrases).fallback:
                return text
            return "[unk]"
        i = f" {raw} ".find(f" {self.wake_phrase} ")
        rest = raw[i + len(self.wake_phrase):] if i >= 0 else raw
        return "[unk]" if "[unk]" in rest else ""

    @staticmethod
    def transcribe(audio: list[bytes], new_rec) -> str:
        rec = new_rec()
        for chunk in audio:
            rec.AcceptWaveform(chunk)
        return json.loads(rec.FinalResult()).get("text", "").strip()

    # ── main loop ──
    def run(self) -> None:
        import sounddevice as sd
        c = self.cfg["clap"]
        # What each clap pattern does: "wake" (screen on + greeting), "listen" (wait for a voice
        # command), any command text, or "" for nothing.
        actions = {"double": c.get("double", "wake"), "triple": c.get("triple", "goodnight")}
        self.detector = det = self.clap_detector()
        use_wake = self.on("wake")
        if use_wake or "listen" in actions.values():   # the speech model only loads if needed
            command_rec, free_rec, new_wake_rec = self.make_recognizers()
        wake_rec = new_wake_rec() if use_wake else None
        if wake_rec:
            wake_rec.SetWords(True)                   # word start times: to cut audio at the wake phrase
        utterance: list[bytes] = []                   # audio since the wake recognizer's last result
        fed = 0                                       # blocks given to wake_rec since its last Reset()
        self.q = q = queue.Queue()
        self.mac.keep_awake(os.getpid())
        self.start_background()

        def callback(indata, frames, t, status):
            q.put(indata.copy())

        name = self.cfg["assistant"]["name"]
        wake = f'"{self.wake_phrase}, ..." = command   ' if use_wake else ""
        print(f"{name} is ready.  {wake}👏👏 = {actions['double'] or 'off'}   "
              f"👏👏👏 = {actions['triple'] or 'off'}   (Ctrl+C to stop)")
        with sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16", callback=callback,
                            device=self.mic()):
            while True:
                block = q.get()
                event = det.feed(block[:, 0])
                action = actions.get(event)
                if wake_rec and not action:
                    # Stage 1: a tiny recognizer that only knows the wake phrase (cheap to run all day).
                    utterance.append(bytes(block))
                    fed += 1
                    if not wake_rec.AcceptWaveform(utterance[-1]):
                        del utterance[:-300]              # keep at most ~10 s
                        continue
                    result = json.loads(wake_rec.Result())
                    audio, utterance = utterance, []
                    start = self.wake_start(result)
                    if start is None:
                        continue
                    # Keep only audio from the wake phrase on: what was said before it is none of
                    # our business (and must never reach an online AI).
                    first = fed - len(audio)                  # block number of audio[0]
                    audio = audio[max(0, int(start * RATE / BLOCK) - first - 3):]
                    print(f"🗣  {self.wake_phrase}!")
                    self.mac.wake_display()
                    self.unmute_after_goodnight()
                    self.safely(self.voice_command, audio, command_rec, free_rec)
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
                            self.safely(self.voice_command, [], command_rec, free_rec)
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

    def clap_detector(self) -> ClapDetector:
        c = self.cfg["clap"]
        return ClapDetector(RATE, BLOCK, c["threshold"], c["min_gap"], c["max_gap"], c["max_clap_length"],
                            c["cooldown"], c.get("min_sharpness", 0.3))

    def wake_start(self, result: dict) -> float | None:
        """When the wake phrase began (seconds since the recognizer's last reset), or None."""
        words = [w["word"] for w in result.get("result", [])]
        wake = self.wake_phrase.split()
        for i in range(len(words) - len(wake) + 1):
            if words[i:i + len(wake)] == wake:
                return result["result"][i]["start"]
        return None

    def safely(self, fn, *args) -> None:
        """One command going wrong shouldn't stop HOMEBASE listening."""
        try:
            fn(*args)
        except Exception:
            import traceback
            traceback.print_exc()
            self.say("Sorry, something went wrong.")

    def voice_command(self, audio: list[bytes], command_rec, free_rec) -> None:
        """Stage 2. `audio` is what the wake recognizer heard so far (empty after a clap); the
        command may be in it ("hey mini, what time is it"), partly in it, or still to come."""
        self.mac.beep()
        if not audio:                # after a clap: drop the greeting we just spoke. After the wake
            with self.q.mutex:       # word keep everything: you may already be saying the command.
                self.q.queue.clear()
        text, audio = self.listen_for_command(command_rec, audio)
        print(f"  (commands heard {text!r} in {len(audio) * BLOCK / RATE:.1f} s of audio)")
        if text == "[unk]":          # speech, but no command we know: the AI may understand it
            text = ""
            if self.on("ai"):
                free = self.finish_sentence(audio, free_rec)
                print(f"  (free listening heard {free!r})")
                text = self.drop_wake(free)
        else:
            # Reminder messages and project names can be any words, so re-read the audio without
            # the command-only vocabulary to catch "...to call mom".
            action = parse(text, self.phrases).action if text else ""
            if action in FREE_TEXT and self.on(FEATURE[action]):
                free = self.finish_sentence(audio, free_rec)
                print(f"  (free listening heard {free!r})")
                start = free.find(text.split()[0])       # skip "hey mini" and anything before the command
                text = free[start:] if start >= 0 else text
        if text:
            self.handle(text)
        else:                        # never go silent: say we missed it
            self.say(self.cfg["assistant"]["not_understood"])

    def finish_sentence(self, audio: list[bytes], free_rec) -> str:
        """Transcribe `audio` without a grammar and keep reading the mic while you're still
        talking: the command grammar can stop at a short pause halfway a reminder message."""
        rec = free_rec()
        parts = []
        for chunk in audio:
            if rec.AcceptWaveform(chunk):
                parts.append(json.loads(rec.Result())["text"])
        deadline = time.time() + self.cfg["listen"]["max_seconds"]
        while json.loads(rec.PartialResult()).get("partial") and time.time() < deadline:   # mid-sentence
            try:
                data = bytes(self.q.get(timeout=0.5))
            except queue.Empty:
                continue
            if rec.AcceptWaveform(data):
                parts.append(json.loads(rec.Result())["text"])
        parts.append(json.loads(rec.FinalResult())["text"])
        return " ".join(" ".join(parts).split())

    def drop_wake(self, text: str) -> str:
        """Free transcription may spell the wake phrase oddly ("hey many"): drop it if it's close."""
        words, n = text.split(), len(self.wake_phrase.split())
        if len(words) >= n and fuzz.ratio(" ".join(words[:n]), self.wake_phrase) >= 60:
            words = words[n:]
        return " ".join(words)

    def strip_wake(self, text: str) -> str:
        """'[unk] hey mini what time is it' -> 'what time is it'"""
        text = " ".join(text.replace("[unk]", " ").split())
        i = f" {text} ".find(f" {self.wake_phrase} ")
        return text[i + len(self.wake_phrase):].strip() if i >= 0 else text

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


def cli() -> None:
    ap = argparse.ArgumentParser(description="HOMEBASE voice assistant")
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
        sys.exit(subprocess.run(["security", "add-generic-password", "-U", "-a", "homebase",
                                 "-s", ai.keychain_service(args.set_key), "-w"]).returncode)
    cfg = load_config()
    if args.do and not args.dry_run:
        try:
            print(send(cfg, args.do))       # the running HOMEBASE does it (it owns the reminders)
            return
        except urllib.error.HTTPError as e:
            sys.exit(f"HOMEBASE said {e.code}: {e.read().decode()}")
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
    """Send a command to the running HOMEBASE over HTTP."""
    h = cfg.get("http", {})
    host = server.client_host(h.get("host", "127.0.0.1"))
    url = f"http://{f'[{host}]' if ':' in host else host}:{h.get('port', 8765)}/do"
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), headers={
        "Content-Type": "application/json", "X-Homebase-Token": h.get("token", "")})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


if __name__ == "__main__":
    cli()
