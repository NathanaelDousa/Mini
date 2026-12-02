"""Plain checks, no mic or Mac needed:  python3 tests/test_all.py
Runs every tests/test_*.py and mini/skills/*/test_*.py file (not test_voice.py: that one needs the
speech model) on its own, so a crash in one file can't hide the checks in the others. One line per
file at the end."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
files = sorted(f for f in HERE.glob("test_*.py") if f.name not in ("test_all.py", "test_voice.py"))
files += sorted(HERE.parent.glob("mini/skills/*/test_*.py"))
results = []
for f in files:
    print(f"\n── {f.relative_to(HERE.parent)} ──", flush=True)
    code = subprocess.run([sys.executable, str(f)], cwd=HERE.parent).returncode
    results.append((str(f.relative_to(HERE.parent)), "ok" if code == 0 else "FAILED" if code == 1 else f"CRASHED (exit {code})"))

print("\n" + "\n".join(f"{'✓' if r == 'ok' else '✗'} {name}: {r}" for name, r in results))
bad = [name for name, r in results if r != "ok"]
print(f"\nFAILS: {len(bad)} file(s)" + (f": {', '.join(bad)}" if bad else ""))
sys.exit(1 if bad else 0)
