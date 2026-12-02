"""DeepSeek: the OpenAI chat format, no extra package."""
from ... import ai

FEATURE = "deepseek"
KEY = "DEEPSEEK_API_KEY"
SPOKEN = ["deep seek"]                     # the speech model doesn't know "deepseek" as one word
URL = "https://api.deepseek.com"
KNOWN = ["deepseek-flash", "deepseek-v4-pro"]   # fastest first
SETTINGS = {"ai": {"deepseek": {"model": str}}}


def chat(key, p, system, messages, max_tokens, timeout, on_text=None) -> tuple:
    return ai.openai_style(URL, key, p, system, messages, max_tokens, timeout, on_text)


def models(key: str, p: dict) -> list[str]:
    return ai.openai_models(p.get("url", URL), key)
