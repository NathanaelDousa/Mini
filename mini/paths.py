"""Where Mini's code is (ROOT) and where your data is (DATA): settings, state, memory, reminders, models,
the built helpers and the venv.

A git checkout keeps both in one folder, as always. A Homebrew install (a `.homebrew` file next to the
code) keeps data in ~/Library/Application Support/Mini, because `brew upgrade` replaces the code folder.
MINI_DATA, if set, wins.

  python -m mini.paths                    print the data folder
  python -m mini.paths migrate DIR...     copy your data from older installs (nothing moved or deleted)
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_SUPPORT = Path.home() / "Library/Application Support/Mini"
# What migrate copies. Not the venv (rebuilt by the installer) or bin/ (helpers rebuild themselves).
KEEP = ["config.local.toml", "state.json", "memory.json", "reminders.json", "models"]


def data_dir(root: Path = ROOT, env=os.environ) -> Path:
    if env.get("MINI_DATA"):
        return Path(env["MINI_DATA"]).expanduser()
    return APP_SUPPORT if (root / ".homebrew").exists() else root


DATA = data_dir()


def _copy(src: str, dst: str) -> None:
    """Never overwrites; a file gets its real name only once it's fully copied (an installer checks names)."""
    if not os.path.lexists(dst):
        shutil.copy2(src, dst + ".part")
        os.replace(dst + ".part", dst)


def migrate(src: Path, dst: Path = DATA) -> list[str]:
    """Copy what `dst` doesn't have yet from an older install in `src`. Returns what was copied."""
    src, dst, copied = Path(src), Path(dst), []
    if not src.is_dir() or src.resolve() == dst.resolve():
        return copied
    for name in KEEP:
        a, b = src / name, dst / name
        if not a.exists() or (b.exists() and not a.is_dir()):
            continue
        dst.mkdir(parents=True, exist_ok=True)
        if a.is_dir():                         # merged file by file: what dst already has stays
            shutil.copytree(a, b, symlinks=True, dirs_exist_ok=True, copy_function=_copy)
        else:
            _copy(str(a), str(b))
        copied.append(name)
    return copied


if __name__ == "__main__":
    if sys.argv[1:2] == ["migrate"]:
        for d in sys.argv[2:]:
            done = migrate(Path(d))
            if done:
                print(f"Copied from {d} to {DATA}: {', '.join(done)} (the originals are kept)")
    else:
        print(DATA)
