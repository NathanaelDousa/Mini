"""What every test file shares: `from common import *`, then check(...), then done().
Fakes here keep tests off the network, the real state.json and the real AI."""
import http.server
import tomllib
import json
import os
import queue
import socket
import threading
import types
import urllib.error
import urllib.request
from datetime import timedelta
from types import SimpleNamespace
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
from mini.skills.reminders import Reminder, ReminderStore, parse_reminder
from mini.skills import reminders as remskill
from mini.skills import ai as aimod
remskill.store = ReminderStore(Path(tempfile.mkdtemp()) / "reminders.json")   # never the real reminders.json
from mini import ai, helpers, menus, server, settings, skills
from mini.actions import Mac
from mini.main import send
from mini.voice import BLOCK, Voice
ai.ask = lambda *args, **kw: None    # no real AI unless a test fakes it (or reloads ai, as test_menus does)

PHRASES = Assistant(load_config(), dry_run=True).phrases
JSON = {"Content-Type": "application/json"}


def post(port, body, headers):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/do", data=body, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


def get(port, path, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                                           headers=headers or {})) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""



def refused(changes, rules=settings.EDITABLE):
    try:
        settings.check(changes, rules)
        return False
    except ValueError:
        return True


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


def finish():
    print(f"\nFAILS: {fails}")
    sys.exit(fails > 0)


__all__ = [n for n in dir() if not n.startswith('__')]
