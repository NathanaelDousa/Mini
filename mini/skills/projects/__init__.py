""""new project retro mac" -> ~/Movies/Projects/Retro Mac/{footage,audio,...} + a copy of your template ([projects])."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from ...commands import Intent

FEATURE = "projects"
HELP = ("Projects", "“New project …” folders", "make project folders", ["new project retro mac"])
STARTS = ["new project", "create a new project", "make a new project", "new project called"]   # the rest: its name
PHRASES = [f"{s} [unk]" for s in STARTS]
AI = "new project <name>"
ACTIONS = ["project"]
FREE_TEXT = {"project"}
ORDER = 30          # before the other skills, as before: "new project storage" is a project, not disk


def parse(t: str, guard: bool = True) -> Intent | None:
    # The name may be missing here: the speech grammar can't hear free words, so the
    # audio gets re-read without it (see FREE_TEXT in main.py).
    m = re.match(r"^(new|(create|make|start)( a)?( new)?) project\b( called| named)?\s*(.*)$", t)
    return Intent("project", m.group(6)) if m else None


def handle(a, intent: Intent) -> None:
    p = a.cfg.get("projects", {})
    if not intent.target:
        a.say("Say the name too, like: new project retro mac.")
        return
    try:
        path, created = create_project(p.get("root", "~/Movies/Projects"), intent.target,
                                       p.get("folders", ["footage", "audio", "graphics", "exports"]),
                                       p.get("template", ""))
    except (ValueError, OSError) as e:
        print(f"  project failed: {e}")
        a.say("I couldn't create that project.")
        return
    a.say(f"Project {path.stem} is ready." if created else f"Project {path.stem} already exists. Opening it.")
    a.mac.open_path(path)

def create_project(root: str, name: str, folders: list[str], template: str = "") -> tuple[Path, bool]:
    """Returns (path to open, created). Opens the template copy if there is one, else the folder."""
    clean = re.sub(r'[/\\:*?"<>|]', " ", name)            # characters a folder name can't hold
    clean = " ".join(clean.split()).lstrip(". ").title()   # no "..": stay inside root
    if not clean:
        raise ValueError("empty project name")
    path = Path(os.path.expanduser(root)) / clean
    if path.exists():
        return path, False
    for f in folders:
        (path / f).mkdir(parents=True, exist_ok=True)
    path.mkdir(parents=True, exist_ok=True)
    template = os.path.expanduser(template)
    if template and Path(template).is_file():
        copy = path / f"{clean}{Path(template).suffix}"
        shutil.copy2(template, copy)
        return copy, True
    return path, True
