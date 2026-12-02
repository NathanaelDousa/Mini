"""Exports: "your export is done". Notices when a render (Premiere, Media Encoder, OBS...) has finished writing a new file.

A file counts as done once its size has stopped changing for `settle` seconds. Files that
already exist at start-up are never announced. Folders may use wildcards, e.g.
"~/Movies/Projects/*/exports" also covers projects you create later.
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

FEATURE = "exports"
EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".mkv", ".avi", ".gif", ".wav", ".mp3", ".aac"}


class ExportWatcher:
    def __init__(self, folders: list[str], settle: float = 10, interval: float = 5):
        self.patterns = [os.path.expanduser(f) for f in folders]
        self.settle, self.interval = settle, interval
        self.next_poll = 0.0
        self.growing: dict[Path, tuple[int, float]] = {}   # file -> (size, when it last changed)
        self.seen = set(self._files())

    def _files(self) -> list[Path]:
        out = []
        for d in (d for pattern in self.patterns for d in glob.glob(pattern)):
            try:
                out += [p for p in Path(d).iterdir() if p.suffix.lower() in EXTENSIONS and not p.name.startswith(".")]
            except OSError:                    # a file matched the pattern, or no permission: skip it
                pass
        return out

    def poll(self, now: float) -> list[Path]:
        """Call often; returns files that just finished. Only looks at the disk every `interval` s."""
        if now < self.next_poll:
            return []
        self.next_poll = now + self.interval
        done = []
        for p in self._files():
            if p in self.seen:
                continue
            try:
                size = p.stat().st_size
            except FileNotFoundError:          # renamed or deleted mid-render
                continue
            old = self.growing.get(p)
            if old is None or old[0] != size or size == 0:
                self.growing[p] = (size, now)
            elif now - old[1] >= self.settle:
                del self.growing[p]
                self.seen.add(p)
                done.append(p)
        return done


def spoken_name(p: Path) -> str:
    """'retro_mac-v3.mp4' -> 'retro mac v3'"""
    return " ".join(p.stem.replace("_", " ").replace("-", " ").split())


_watcher: ExportWatcher | None = None     # made on the first tick: files there at start-up don't count


def tick(a, now: float) -> None:
    global _watcher
    if _watcher is None:
        e = a.cfg.get("exports", {})
        _watcher = ExportWatcher(e.get("folders", []), e.get("settle_seconds", 10))
    for f in _watcher.poll(now):
        a.ring("Export done", f.name, f"Your export {spoken_name(f)} is done.", sound=False)
