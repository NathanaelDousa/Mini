"""ChatGPT (OpenAI): the OpenAI chat format, no extra package."""
import re

from ... import ai

FEATURE = "openai"
KEY = "OPENAI_API_KEY"
SPOKEN = ["open ai"]                       # the speech model doesn't know "chatgpt" or "gpt"
URL = "https://api.openai.com/v1"
KNOWN = ["gpt-4o-mini"]
SETTINGS = {"ai": {"openai": {"model": str}}}


def chat(key, p, system, messages, max_tokens, timeout, on_text=None) -> tuple:
    return ai.openai_style(URL, key, p, system, messages, max_tokens, timeout, on_text)


def models(key: str, p: dict) -> list[str]:
    return [m for m in ai.openai_models(p.get("url", URL), key)
            if re.match(r"(gpt-|o\d|chatgpt)", m) and not re.search(r"audio|realtime|tts|transcribe|image|search", m)]
