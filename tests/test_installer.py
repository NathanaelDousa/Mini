"""The install-time feature checklist (mini/installer.py) and install.sh's download helper."""
from common import *  # noqa: F401,F403
import subprocess
from mini import commands, installer

saved = []
real_save = settings.save_local
settings.save_local = lambda path, changes: saved.append(changes)      # never the real config.local.toml
mods = installer.modules()
check("installer: a checklist line per skill with its own switch", ({"news", "weather", "maps", "reminders"} <= set(mods),
                                                                  "calls" in mods), (True, False))
check("installer: the line says what it costs", installer.line("weather", mods["weather"]),
      "Weather: Open-Meteo, for your home (online, no key) (uses the internet, needs maps)")
on = installer.choose(["news", "weather"])
check("installer: --features turns those on and the rest off", (on["news"], on["reminders"], saved[-1] == {"features": on}),
      (True, False, True))
check("installer: weather without maps is off too", on["weather"], False)
check("installer: voices are listed even when not installed; --features leaves them as they were",
      (on["piper"], on["kokoro"]), (True, True))   # both on by default
on = installer.choose(["news"], also=["kokoro"], without=["piper"])
check("installer: --kokoro and --no-piper", (on["news"], on["kokoro"], on["piper"]), (True, True, False))
import builtins
answers, asked = iter(["n", ""] + [""] * 30), []
real_input, real_tty = builtins.input, sys.stdin.isatty
builtins.input, sys.stdin.isatty = (lambda q: asked.append(q) or next(answers)), (lambda: True)
on = installer.choose(None)
builtins.input, sys.stdin.isatty = real_input, real_tty
features = load_config().get("features", {})
first = list(mods)[0]                                       # "n": off; then one that's on, with no needs, stays on
second = next(n for n, s in mods.items() if n != first and not s.MODULE.get("needs")
              and features.get(s.FEATURE, s.MODULE.get("default", True)))
check("installer: asks for each, Enter keeps what's set", (len(asked), on[mods[first].FEATURE], on[mods[second].FEATURE]),
      (len(mods), False, True))
try:
    installer.choose(["nope"])
    check("installer: unknown feature refused", "accepted", "refused")
except SystemExit:
    check("installer: unknown feature refused", "refused", "refused")

# plan: what the features that are on need (a fake module with a package and a model)
fake = SimpleNamespace(**commands.OPTIONAL)
vars(fake).update(__name__="mini.skills.fakevoice", NAME="fakevoice", FEATURE="fakevoice", MODULE={
    "label": "Fake voice", "about": "x", "pip": ["fake-onnx"],
    "models": [{"url": "https://example.com/v.onnx", "sha256": "ab12", "to": "models/fake/v.onnx", "size": "(~5 MB)"}]})
commands.ALL.append(fake)
check("installer: plan lists packages and downloads", installer.plan()[-2:],
      ["pip fake-onnx", "get ab12 models/fake/v.onnx https://example.com/v.onnx Fake voice (~5 MB)"])
commands.ALL.remove(fake)
settings.save_local = real_save

# install.sh's fetch(): a download that doesn't match its checksum isn't kept (file:// URL: no network)
fetch = subprocess.run(["sed", "-n", "/^fetch() {/,/^}/p", str(Path(__file__).resolve().parent.parent / "install.sh")],
                       capture_output=True, text=True).stdout
with tempfile.TemporaryDirectory() as d:
    src = Path(d) / "src.bin"
    src.write_bytes(b"model")
    good = __import__("hashlib").sha256(b"model").hexdigest()
    run = lambda sha, to: subprocess.run(["bash", "-c", fetch + f'\nfetch "file://{src}" "{d}/{to}" "{sha}"'], capture_output=True).returncode
    check("install.sh fetch: right checksum -> kept", (run(good, "a.bin"), (Path(d) / "a.bin").exists()), (0, True))
    check("install.sh fetch: wrong checksum -> not kept", (run("00" * 32, "b.bin") != 0, (Path(d) / "b.bin").exists(),
                                                           (Path(d) / "b.bin.part").exists()), (True, False, False))

finish()
