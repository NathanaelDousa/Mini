"""Ollama: the AI runs on this Mac. No key, nothing leaves the machine (ollama.com)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ... import ai

FEATURE = "ollama"
SPOKEN = ["llama", "local"]                 # the speech model doesn't know "ollama"
URL = "http://127.0.0.1:11434"
KNOWN = ["llama3.2:1b", "llama3.2:3b"]      # fastest first
SETTINGS = {"ai": {"ollama": {"model": str}}}


def ready(url: str = URL) -> bool:
    """Is it running? (it needs no key)"""
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=0.5):
            return True
    except OSError:
        return False


def models(key: str, p: dict) -> list[str]:
    """The models you've pulled."""
    with urllib.request.urlopen(f"{p.get('url', URL)}/api/tags", timeout=3) as r:
        return sorted(m["name"] for m in json.load(r).get("models", []))


def chat(key, p: dict, system: str, messages: list[dict], max_tokens: int, timeout: float, on_text=None) -> tuple:
    body = {
        "model": p.get("model", "llama3.2:3b"),
        "stream": bool(on_text),
        "format": ai.SCHEMA,                       # structured output: always valid JSON
        # How long the model stays in memory after a question. Short, because RAM is shared
        # with Premiere and Photoshop; the next question after that loads it again (a few seconds).
        "keep_alive": p.get("keep_alive", "5m"),
        "options": {"num_predict": max_tokens},
        "messages": [{"role": "system", "content": system}, *messages],
    }
    req = urllib.request.Request(f"{p.get('url', URL)}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=max(timeout, 30)) as r:   # loading the model takes a moment
            if on_text:                      # one JSON object per line; the last has "done" and the counts
                text = ""
                for line in r:
                    out = json.loads(line)
                    text += out.get("message", {}).get("content", "")
                    on_text(text)
                out["message"] = {"content": text}
            else:
                out = json.load(r)
        used = (out.get("prompt_eval_count"), out["eval_count"]) if "eval_count" in out else None
        return ai.reply_json(out["message"]["content"]), used
    except urllib.error.URLError as e:
        if isinstance(e.reason, ConnectionRefusedError):
            raise RuntimeError("Ollama isn't running (install it from ollama.com, then: ollama pull "
                               f"{body['model']})") from None
        raise
