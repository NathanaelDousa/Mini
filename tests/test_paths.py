"""The data folder (mini/paths.py): a git checkout keeps data next to the code, a Homebrew install keeps it in
~/Library/Application Support/Mini, and migrate copies older data over without ever overwriting or deleting."""
from common import *  # noqa: F401,F403
import shutil
import subprocess
from mini import paths

with tempfile.TemporaryDirectory() as d:
    root = Path(d) / "code"
    root.mkdir()
    check("data: a checkout keeps data next to the code", paths.data_dir(root, {}), root)
    (root / ".homebrew").write_text("")
    check("data: a Homebrew install uses Application Support", paths.data_dir(root, {}), paths.APP_SUPPORT)
    check("data: MINI_DATA wins", paths.data_dir(root, {"MINI_DATA": "/x/y"}), Path("/x/y"))
    check("data: this checkout (no .homebrew) keeps data here", paths.DATA, paths.ROOT)

    # migrate: an old install with data, a new data folder that already has some
    old, new = Path(d) / "old", Path(d) / "new"
    (old / "models/piper").mkdir(parents=True)
    (old / "models/vosk").mkdir(parents=True)
    (old / "config.local.toml").write_text("old")
    (old / "memory.json").write_text("[1]")
    (old / "models/piper/v.onnx").write_text("old voice")
    (old / "models/vosk/am").write_text("speech")
    (old / ".venv").mkdir()
    (new / "models/piper").mkdir(parents=True)
    (new / "config.local.toml").write_text("new")
    (new / "models/piper/v.onnx").write_text("new voice")
    done = paths.migrate(old, new)
    check("migrate: copies what's missing", ((new / "memory.json").read_text(), (new / "models/vosk/am").read_text()),
          ("[1]", "speech"))
    check("migrate: never overwrites", ((new / "config.local.toml").read_text(), (new / "models/piper/v.onnx").read_text()),
          ("new", "new voice"))
    check("migrate: the originals are kept", sorted(p.name for p in old.iterdir()),
          [".venv", "config.local.toml", "memory.json", "models"])
    check("migrate: not the venv, no .part left", ((new / ".venv").exists(), list(new.rglob("*.part"))), (False, []))
    check("migrate: says what it copied", done, ["memory.json", "models"])
    check("migrate: into itself or from nowhere does nothing", (paths.migrate(new, new), paths.migrate(Path(d) / "no", new)),
          ([], []))
    fresh = Path(d) / "fresh"
    paths.migrate(old, fresh)
    check("migrate: creates the data folder", (fresh / "config.local.toml").read_text(), "old")

    # run.sh: with .homebrew it runs the venv in Application Support (HOME is a temp folder here)
    shutil.copy(paths.ROOT / "run.sh", root / "run.sh")
    venv = Path(d) / "Library/Application Support/Mini/.venv/bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text('#!/bin/bash\necho "$MINI_DATA"\n')
    (venv / "python").chmod(0o755)
    out = subprocess.run([str(root / "run.sh")], capture_output=True, text=True, env={**os.environ, "HOME": d,
                                                                                    "MINI_DATA": ""}).stdout.strip()
    check("run.sh: a Homebrew install runs from Application Support", out, f"{d}/Library/Application Support/Mini")
    out = subprocess.run([str(root / "run.sh"), "--update"], capture_output=True, text=True, env={**os.environ, "HOME": d})
    check("run.sh --update: a Homebrew install says brew upgrade (no git pull)", ("brew upgrade" in out.stdout, out.returncode),
          (True, 1))

finish()
