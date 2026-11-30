"""'new project retro mac' -> ~/Movies/Projects/Retro Mac/{footage,audio,...} + a copy of your template."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path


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
