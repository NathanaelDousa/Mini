"""The Claude provider module: only there when its SDK is installed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

import importlib.util
from mini import ai
from mini.skills import claude

sdk = importlib.util.find_spec("anthropic") is not None
check("claude: a provider only with the anthropic package", ("claude" in ai.providers(), "claude" in settings.PROVIDERS),
      (sdk, sdk))
check("claude: its models, fastest first (no API to list them)", claude.models("", {})[0], "claude-haiku-5-5")
if not sdk:
    check("claude: not installed -> it can't be picked in Settings", refused({"ai": {"providers": ["claude"]}}), True)
finish()
