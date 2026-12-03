"""Claude, Anthropic's AI, through its SDK (installed only when chosen: ./install.sh --claude)."""
from __future__ import annotations

import importlib.util
import json

from ... import ai

FEATURE = "claude"
KEY = "ANTHROPIC_API_KEY"
SPOKEN = ["claude"]
# Fastest first ("switch to the faster model"); there's no free list of models without the SDK, so these.
KNOWN = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
SETTINGS = {"ai": {"claude": {"model": str, "effort": ("low", "medium", "high")}}}


def installed() -> bool:
    return importlib.util.find_spec("anthropic") is not None


def chat(key: str, p: dict, system: str, messages: list[dict], max_tokens: int, timeout: float, on_text=None) -> tuple:
    import anthropic
    client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1)
    response = client.beta.messages.create(
        model=p.get("model", "claude-opus-5-5"),
        max_tokens=2000,                           # room for thinking; the prompt keeps answers short
        system=system,
        messages=messages,
        output_config={"effort": p.get("effort", "low"), "format": {"type": "json_schema", "schema": ai.SCHEMA}},
        # If this model declines a request, the API retries it on a fallback model by itself.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    used = (response.usage.input_tokens, response.usage.output_tokens)
    if response.stop_reason == "refusal":
        return None, used
    return ai.reply_json(next(b.text for b in response.content if b.type == "text")), used


def models(key: str, p: dict) -> list[str]:
    return KNOWN
