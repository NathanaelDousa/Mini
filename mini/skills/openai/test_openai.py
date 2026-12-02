"""The ChatGPT provider module: only chat models in its list."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

from mini import ai
from mini.skills import openai

real = ai.openai_models
ai.openai_models = lambda base, key: ["dall-e-3", "gpt-4o-mini", "gpt-4o-mini-tts", "o3", "text-embedding-3-small",
                                      "whisper-1", "gpt-4o-realtime-preview"]
check("models: chat models only", openai.models("sk", {}), ["gpt-4o-mini", "o3"])
ai.openai_models = real
finish()
