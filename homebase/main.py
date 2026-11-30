"""HOMEBASE — clap twice and say a command. Clap three times for goodnight.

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
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from .actions import IS_MAC, Mac
from .apps import AppIndex
from .clap import ClapDetector
from .commands import COMMAND_VOCAB, Intent, normalize, parse
from .reminders import REMINDER_VOCAB, ReminderStore, describe, parse_reminder
from . import server

ROOT = Path(__file__).resolve().parent.parent
RATE = 16000
BLOCK = 512          # 32 ms per block

# Which [features] switch each built-in intent belongs to. Anything not listed is always on.
FEATURE = {"open": "apps", "close": "apps", "volume": "volume", "time": "time", "sleep": "screen",
           "lock": "screen", "remind": "reminders", "reminders_list": "reminders",
           "reminders_clear": "reminders", "goodnight": "goodnight"}


def load_config() -> dict:
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


class Assistant:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.cfg = cfg
        a = cfg["assistant"]
        self.mac = Mac(a["voice"], dry_run or not IS_MAC)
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

    def _handle(self, text: str) -> Intent:
        intent = parse(text, self.phrases)
        print(f"  heard: {text!r} -> {intent.action} {intent.target}")
        m = self.mac
        if not self.on(FEATURE.get(intent.action)):
            self.say(self.cfg["assistant"]["not_understood"])
        elif intent.action in ("open", "close"):
            app = self.apps.resolve(intent.target)
            if not app:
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
        elif intent.action == "hello":
            self.say("At your service.")
        elif intent.action == "cancel":
            pass
        else:
            self.say(self.cfg["assistant"]["not_understood"])
        return intent

    def start_background(self) -> None:
        """Reminder checks and the HTTP endpoint, if their features are on."""
        if self.on("reminders"):
            threading.Thread(target=self.reminder_loop, daemon=True).start()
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

    def reminder_loop(self) -> None:
        cfg = self.cfg.get("reminders", {})
        while True:
            for r in self.reminders.pop_due():
                print(f"⏰ reminder: {r.message}")
                self.mac.wake_display()
                self.unmute_after_goodnight()
                if cfg.get("notification", True):
                    self.mac.notify("Reminder", r.message)
                for _ in range(int(cfg.get("repeat_sound", 2))):
                    self.mac.play(ROOT / cfg.get("sound", "sounds/reminder.wav"), wait=True)
                self.say(f"Reminder: {r.message}")
            time.sleep(1)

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

    # ── speech recognition ──
    def make_recognizers(self):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        model_path = ROOT / self.cfg["listen"]["model_path"]
        if not model_path.exists():
            sys.exit(f"Speech model not found at {model_path}. Run ./install.sh first.")
        model = Model(str(model_path))
        free = lambda: KaldiRecognizer(model, RATE)
        if self.cfg["listen"].get("use_grammar", True):
            words = sorted(COMMAND_VOCAB | self.apps.vocabulary() | set(" ".join(self.phrases).split())
                           | (REMINDER_VOCAB if self.on("reminders") else set()))
            grammar = json.dumps([" ".join(words), "[unk]"])
            return (lambda: KaldiRecognizer(model, RATE, grammar)), free
        return free, free

    def listen_for_command(self, new_rec) -> tuple[str, list[bytes]]:
        rec = new_rec()
        audio: list[bytes] = []
        deadline = time.time() + self.cfg["listen"]["max_seconds"]
        while time.time() < deadline:
            try:
                data = bytes(self.q.get(timeout=0.5))
            except queue.Empty:
                continue
            audio.append(data)
            if rec.AcceptWaveform(data):
                text = json.loads(rec.Result()).get("text", "").replace("[unk]", "").strip()
                if text:
                    return text, audio
        text = json.loads(rec.FinalResult()).get("text", "").replace("[unk]", "").strip()
        return text, audio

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
        # What each clap pattern does: "listen" for a voice command, any command text, or "" for nothing.
        actions = {"double": c.get("double", "listen"), "triple": c.get("triple", "goodnight")}
        self.detector = det = ClapDetector(RATE, BLOCK, c["threshold"], c["min_gap"], c["max_gap"],
                                           c["max_clap_length"], c["cooldown"])
        if "listen" in actions.values():        # the speech model only loads if a clap listens
            command_rec, free_rec = self.make_recognizers()
        self.q = q = queue.Queue()
        self.mac.keep_awake(os.getpid())
        self.start_background()

        def callback(indata, frames, t, status):
            q.put(indata.copy())

        name = self.cfg["assistant"]["name"]
        print(f"{name} is ready.  👏👏 = {actions['double'] or 'off'}   "
              f"👏👏👏 = {actions['triple'] or 'off'}   (Ctrl+C to stop)")
        with sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16", callback=callback):
            while True:
                event = det.feed(q.get()[:, 0])
                action = actions.get(event)
                if not action:
                    continue
                print(f"👏 {event} clap -> {action}")
                if parse(action, self.phrases).action == "goodnight" and self.on("goodnight"):
                    self.goodnight(confirm=True)   # a clap can be an accident, so give a countdown
                else:
                    self.mac.wake_display()
                    self.unmute_after_goodnight()
                    self.welcome_if_idle()
                    if action == "listen":
                        self.mac.beep()
                        with q.mutex:           # drop audio recorded while we were talking
                            q.queue.clear()
                        text, audio = self.listen_for_command(command_rec)
                        # Reminder messages can be any words, so re-read the audio without
                        # the command-only vocabulary to catch "...to call mom".
                        if text and self.on("reminders") and parse(text, self.phrases).action == "remind":
                            text = self.transcribe(audio, free_rec) or text
                        if text:
                            self.handle(text)
                    else:
                        self.handle(action)
                self.last_active = time.time()
                with q.mutex:
                    q.queue.clear()
                det.reset()
                det.quiet_until = det.t + c["cooldown"]  # don't hear our own voice's echo as claps

    def calibrate(self) -> None:
        import numpy as np
        import sounddevice as sd
        thr = self.cfg["clap"]["threshold"]
        print(f"Clap a few times. Current threshold = {thr}  (Ctrl+C to stop)\n")
        top = 0.0
        with sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16") as s:
            while True:
                block, _ = s.read(BLOCK)
                p = float(np.abs(block.astype(np.int32)).max()) / 32768
                top = max(top, p)
                bar = "█" * int(p * 50)
                mark = " ← clap level" if p >= thr else ""
                print(f"\r{p:0.2f} {bar:<50} max {top:0.2f}{mark}   ", end="", flush=True)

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
    ap.add_argument("--dry-run", action="store_true", help="print actions instead of doing them")
    ap.add_argument("--do", metavar="TEXT", help='run one command and exit, e.g. --do "work mode"')
    args = ap.parse_args()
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
