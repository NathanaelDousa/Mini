"""Finds installed apps and fuzzy-matches spoken names to them."""
from __future__ import annotations

import re
from pathlib import Path

from rapidfuzz import fuzz, process

APP_DIRS = [
    Path("/Applications"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path("/Applications/Utilities"),
    Path.home() / "Applications",
]


def scan_apps(dirs=APP_DIRS) -> list[str]:
    """Return app names like 'Adobe Premiere Pro 2026'. Looks one folder deep too,
    because Adobe installs apps as /Applications/Adobe X/Adobe X.app."""
    names: set[str] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        for entry in d.iterdir():
            if entry.suffix == ".app":
                names.add(entry.stem)
            elif entry.is_dir() and not entry.name.startswith("."):
                try:
                    for sub in entry.iterdir():
                        if sub.suffix == ".app":
                            names.add(sub.stem)
                except PermissionError:
                    pass
    return sorted(names)


def _norm(s: str) -> str:
    return " ".join(s.lower().replace("-", " ").replace(".", " ").split())


class AppIndex:
    def __init__(self, apps: list[str], aliases: dict[str, str] | None = None):
        self.apps = apps
        self._norm_apps = {_norm(a): a for a in apps}
        self.aliases = {_norm(k): v for k, v in (aliases or {}).items()}

    @classmethod
    def from_system(cls, aliases=None) -> "AppIndex":
        return cls(scan_apps(), aliases)

    @staticmethod
    def _score(q: str, cand: str, **_) -> float:
        # token_set_ratio: "media encoder" fully inside "adobe media encoder 2026" = 100
        return 0.5 * fuzz.WRatio(q, cand) + 0.5 * fuzz.token_set_ratio(q, cand)

    @staticmethod
    def _version(name: str) -> int:
        nums = re.findall(r"\d+", name)
        return int(nums[-1]) if nums else 0

    def _best(self, q: str, candidates: list[str], cutoff: float) -> str | None:
        """Best match; on a tie prefer the newest version (Photoshop 2027 over 2026)."""
        hits = process.extract(q, candidates, scorer=self._score, score_cutoff=cutoff, limit=8)
        if not hits:
            return None
        top = hits[0][1]
        tied = [h[0] for h in hits if h[1] >= top - 1]
        return max(tied, key=self._version)

    def _match_app(self, query: str, cutoff: float) -> str | None:
        q = _norm(query)
        best = self._best(q, list(self._norm_apps), cutoff)
        return self._norm_apps[best] if best else None

    def resolve(self, query: str, cutoff: float = 72) -> str | None:
        """'premiere pro' -> 'Adobe Premiere Pro 2026' (or None if nothing is close)."""
        q = _norm(query)
        if not q:
            return None
        # 1. exact alias ("editor" -> Visual Studio Code)
        if q in self.aliases:
            return self._match_app(self.aliases[q], cutoff=60) or self.aliases[q]
        # 2. best fuzzy match across app names and alias keys
        candidates = {**{k: ("alias", k) for k in self.aliases}, **{k: ("app", k) for k in self._norm_apps}}
        best = self._best(q, list(candidates), cutoff)
        if not best:
            return None
        kind, key = candidates[best]
        if kind == "alias":
            return self._match_app(self.aliases[key], cutoff=60) or self.aliases[key]
        return self._norm_apps[key]

    def spoken_names(self) -> list[str]:
        """App names and aliases as someone would say them: 'adobe photoshop 2027' -> also
        'adobe photoshop' and 'photoshop' (version numbers and the brand are rarely spoken)."""
        out: set[str] = set(self.aliases)
        for name in self._norm_apps:
            words = [w for w in name.split() if w.isalpha()]
            out.add(" ".join(words))
            if len(words) > 1 and words[0] in ("adobe", "microsoft", "apple", "google"):
                out.add(" ".join(words[1:]))
        return sorted(n for n in out if n)
