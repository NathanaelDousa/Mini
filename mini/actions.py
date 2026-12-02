"""Everything that touches macOS. On other systems it only prints (dry run)."""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

from . import helpers
from .kokoro import lead_in

IS_MAC = sys.platform == "darwin"

# JavaScript for Automation via AppKit: needs no System Events permission and returns
# the .app file names, the same names AppIndex and keep_open use.
_REGULAR_APPS = ('ObjC.import("AppKit"); $.NSWorkspace.sharedWorkspace.runningApplications.js'
                 '.filter(a => a.activationPolicy == 0)')
_APP_NAME = 'a.bundleURL.lastPathComponent.js.replace(/\\.app$/, "")'
LIST_APPS_JS = f'{_REGULAR_APPS}.map(a => {_APP_NAME}).join("\\n")'
# terminate = a normal Quit: apps with unsaved work still ask to save. It returns at
# once (no 2-minute wait on a save dialog) and never launches an app that isn't running.
QUIT_APPS_JS = (f'function run(argv) {{ const want = new Set(argv.map(n => n.toLowerCase())); '
                f'{_REGULAR_APPS}.forEach(a => {{ if (want.has({_APP_NAME}.toLowerCase())) a.terminate; }}); }}')


class Mac:
    def __init__(self, voice: str = "Daniel", dry_run: bool = not IS_MAC, rate: int = 0,
                 piper_model: str | Path | None = None, kokoro=None):
        self.voice = voice           # the macOS voice: only a backup if Piper/Kokoro fail
        self.rate = rate             # words per minute, 0 = the voice's normal speed
        self.piper_model = piper_model   # a Piper .onnx voice: light and natural
        self.kokoro = kokoro         # a kokoro.KokoroVoice: the realistic (heavier) voice
        self.dry_run = dry_run
        self.hush = threading.Event()    # set: stop talking now (you cut in with "stop" or "hey mini")
        self.on_sound = lambda: None     # called as each sound starts playing (main.py times replies)

    def _run(self, *cmd: str, wait: bool = True) -> None:
        if self.dry_run:
            print("  [dry-run]", " ".join(cmd))
            return
        if wait:
            subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _osa(self, script: str, *args: str) -> None:
        # User text goes in as argv, never pasted into the script, so quotes can't break it.
        self._run("osascript", "-e", script, *args)

    # ── speech & sound ──
    def say(self, text) -> None:
        """Speak `text`: a string, or sentences as they come in (an AI answer that is still being
        written). Stops early when `hush` is set."""
        self.hush.clear()
        parts = iter([text] if isinstance(text, str) else text)
        taken: list[str] = []            # sentences already handed to a voice, for the fallback

        def take():
            for p in parts:
                if self.hush.is_set():
                    return
                print(f"  🗣  {p}")
                taken.append(p)
                yield p
        if self.kokoro and not self.dry_run:
            try:
                return self.kokoro.speak(take(), self.afplay, self.hush)
            except Exception as e:           # missing package, broken model...: still speak
                print(f"  (Kokoro failed: {e}; using Piper)")
                parts, taken[:] = iter([" ".join([*taken, *parts])]), []
        for p in take():
            if self.piper_model and not self.dry_run:
                try:
                    self._piper_say(p)
                    continue
                except Exception as e:
                    print(f"  (Piper failed: {e}; using the macOS voice)")
            cmd = ["say", "-v", self.voice, *(["-r", str(self.rate)] if self.rate else []), p]
            if self.dry_run:
                self._run(*cmd)
                continue
            self.on_sound()
            self._stoppable(cmd)

    def afplay(self, path: str | Path) -> None:
        """Play a sound file, waiting for it to end unless `hush` stops it first."""
        if self.dry_run or self.hush.is_set():
            return
        self.on_sound()
        self._stoppable(["afplay", str(path)])

    def _stoppable(self, cmd: list[str]) -> None:
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while p.poll() is None:
            if self.hush.wait(0.03):
                p.terminate()
                p.wait()
                return

    def _piper_say(self, text: str) -> None:
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            self._piper_wav(text, f.name)
            self.afplay(f.name)

    def _piper_wav(self, text: str, path: str) -> None:
        # Loaded per sentence (~0.5 s) and released after, so it holds no RAM between commands.
        from piper import PiperVoice, SynthesisConfig
        voice = PiperVoice.load(str(self.piper_model))
        speed = SynthesisConfig(length_scale=175 / self.rate if self.rate else 1.0)
        with wave.open(path, "wb") as w:
            voice.synthesize_wav(text, w, syn_config=speed)
        with wave.open(path) as r:                   # a lead-in Bluetooth headphones can wake up on
            params, frames = r.getparams(), r.readframes(r.getnframes())
        with wave.open(path, "wb") as w:
            w.setparams(params)
            w.writeframes(bytes(int(params.framerate * lead_in()) * params.sampwidth * params.nchannels) + frames)

    def render(self, text: str) -> Path | None:
        """`text` as a sound file, made once: so a short reply plays at once instead of after
        ~0.5 s of loading Piper. Files live in the temp folder (a few KB each)."""
        if self.dry_run:
            return None
        # Named after what it says and how, so a restart reuses it.
        how = (text, self.voice, self.rate, str(self.piper_model), self.kokoro and (self.kokoro.voice, self.kokoro.speed), lead_in())
        name = hashlib.sha1(repr(how).encode()).hexdigest()[:16]
        path = Path(tempfile.gettempdir()) / f"mini-{name}.{'wav' if self.piper_model or self.kokoro else 'aiff'}"
        if path.exists():
            return path
        try:
            if self.kokoro:
                self.kokoro.wav(text, path)
            elif self.piper_model:
                self._piper_wav(text, str(path))
            else:
                self._run("say", "-v", self.voice, *(["-r", str(self.rate)] if self.rate else []), "-o", str(path), text)
        except Exception as e:
            print(f"  (couldn't prepare {text!r}: {e})")
            return None
        return path

    def say_quick(self, text: str) -> None:
        """say(), from a ready sound file when there is one."""
        path = self.render(text)
        if path and path.exists():
            print(f"  🗣  {text}")
            self.hush.clear()
            self.afplay(path)
        else:
            self.say(text)

    def play(self, path: str | Path, wait: bool = True) -> None:
        if Path(path).exists():
            self._run("afplay", str(path), wait=wait)

    # ── apps ──
    def open_app(self, name: str) -> None:
        self._run("open", "-a", name)

    def place_windows(self, screens: dict[str, int]) -> None:
        """Move each app's window to its screen ({"Spotify": 2}) once it shows up. In the
        background: a mode shouldn't wait for Photoshop to finish starting."""
        if screens and self.dry_run:
            print("  [dry-run] windows", screens)
        elif screens:
            threading.Thread(target=self._place, args=(screens,), daemon=True).start()

    def _place(self, screens: dict[str, int]) -> None:
        try:
            reply = helpers.run("windows", "move", *[x for app, n in screens.items() for x in (app, str(n))], timeout=70)
        except Exception as e:           # no permission, no Xcode tools...: the apps are open anyway
            print(f"  (couldn't move windows: {e})")
            return
        if reply.get("skipped"):         # one display, a display that's gone, or an app that never opened
            print(f"  (left where they opened: {', '.join(reply['skipped'])})")

    def window_screens(self, apps: list[str]) -> dict:
        """{"screens": 2, "apps": {"Spotify": 2}}: which display each open app is on now."""
        if self.dry_run:
            return {"screens": 1, "apps": {}}
        return helpers.run("windows", "where", *apps, timeout=20)

    def quit_apps(self, names: list[str]) -> None:
        if names:
            self._run("osascript", "-l", "JavaScript", "-e", QUIT_APPS_JS, *names)

    def quit_app(self, name: str) -> None:
        self.quit_apps([name])

    def run_shortcut(self, name: str) -> None:
        """One of your Apple Shortcuts (made in the Shortcuts app)."""
        self._run("shortcuts", "run", name, wait=False)

    def run_shell(self, command: str) -> None:
        """A [commands] `run` line from the user's own config, run like in Terminal."""
        if self.dry_run:
            print("  [dry-run]", command)
        else:
            subprocess.Popen(command, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open_path(self, path: str | Path) -> None:
        self._run("open", str(path))

    def spotify(self, what: str) -> str:
        """next | previous | pause | play | now. Returns "song by artist" for `now`, "" if nothing."""
        script = {"next": "next track", "previous": "previous track", "pause": "pause", "play": "play",
                  "now": 'if player state is playing then return (name of current track) & " by " '
                         '& (artist of current track)'}[what]
        if self.dry_run:
            print(f"  [dry-run] spotify {what}")
            return "Some Song by Some Artist" if what == "now" else ""
        # Only `play` may start Spotify; the rest do nothing when it isn't running.
        guard = "" if what == "play" else 'if application "Spotify" is running then '
        out = subprocess.run(["osascript", "-e", f'{guard}tell application "Spotify" to {script}'],
                             capture_output=True, text=True).stdout
        return out.strip()

    def notify(self, title: str, text: str) -> None:
        self._osa('on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv) '
                  'sound name "Glass"\nend run', title, text)

    def add_apple_reminder(self, text: str, seconds_from_now: float) -> None:
        """Also put it in Apple's Reminders app, so it syncs to your iPhone."""
        # (current date) + seconds avoids date strings, which depend on the Mac's region settings.
        self._osa('on run argv\ntell application "Reminders" to make new reminder with properties '
                  '{name:(item 1 of argv), remind me date:((current date) + (item 2 of argv as integer))}'
                  '\nend run', text, str(int(seconds_from_now)))

    def running_apps(self) -> list[str]:
        if self.dry_run:
            return ["Adobe Premiere Pro 2026", "Brave Browser", "Spotify", "Finder", "Tailscale"]
        out = subprocess.run(["osascript", "-l", "JavaScript", "-e", LIST_APPS_JS],
                             capture_output=True, text=True).stdout
        return [a for a in out.splitlines() if a]

    # ── system ──
    def wake_display(self) -> None:
        self._run("caffeinate", "-u", "-t", "2", wait=False)

    def display_sleep(self) -> None:
        self._run("pmset", "displaysleepnow")

    def lock(self) -> None:
        self._osa('tell application "System Events" to keystroke "q" using {control down, command down}')

    def volume(self, how: str) -> None:
        scripts = {
            "up": "set volume output volume ((output volume of (get volume settings)) + 12)",
            "down": "set volume output volume ((output volume of (get volume settings)) - 12)",
            "mute": "set volume with output muted",
            "unmute": "set volume without output muted",
        }
        self._osa(scripts[how])

    def volume_settings(self) -> tuple[int, bool]:
        """(output volume 0-100, muted), to put it back later ("undo that")."""
        if self.dry_run:
            return 50, False
        out = subprocess.run(["osascript", "-e", "get volume settings"], capture_output=True, text=True).stdout
        level = re.search(r"output volume:(\d+)", out)
        return (int(level.group(1)) if level else 50), "output muted:true" in out

    def set_volume(self, level: int, muted: bool) -> None:
        self._osa(f"set volume output volume {int(level)}" + (" with output muted" if muted else " without output muted"))

    def keep_awake(self, pid: int) -> None:
        """Stop the Mac from sleeping (the screen may still sleep) while we run."""
        self._run("caffeinate", "-i", "-w", str(pid), wait=False)
