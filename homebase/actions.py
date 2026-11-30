"""Everything that touches macOS. On other systems it only prints (dry run)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

IS_MAC = sys.platform == "darwin"
BEEP = Path(__file__).resolve().parent.parent / "sounds" / "listen.wav"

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
    def __init__(self, voice: str = "Zarvox", dry_run: bool = not IS_MAC):
        self.voice = voice
        self.dry_run = dry_run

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
    def say(self, text: str) -> None:
        print(f"  🗣  {text}")
        self._run("say", "-v", self.voice, text)

    def play(self, path: str | Path, wait: bool = True) -> None:
        if Path(path).exists():
            self._run("afplay", str(path), wait=wait)

    def beep(self) -> None:
        self.play(BEEP, wait=True)

    # ── apps ──
    def open_app(self, name: str) -> None:
        self._run("open", "-a", name)

    def quit_apps(self, names: list[str]) -> None:
        if names:
            self._run("osascript", "-l", "JavaScript", "-e", QUIT_APPS_JS, *names)

    def quit_app(self, name: str) -> None:
        self.quit_apps([name])

    def run_shell(self, command: str) -> None:
        """A [commands] `run` line from the user's own config, run like in Terminal."""
        if self.dry_run:
            print("  [dry-run]", command)
        else:
            subprocess.Popen(command, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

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

    def keep_awake(self, pid: int) -> None:
        """Stop the Mac from sleeping (the screen may still sleep) while we run."""
        self._run("caffeinate", "-i", "-w", str(pid), wait=False)
