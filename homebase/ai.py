"""Optional AI brain: questions ("ask ...") and anything HOMEBASE didn't understand.

The AI gets what you said plus the commands HOMEBASE knows, and replies with JSON:
    {"command": "pause the music", "answer": ""}   or   {"command": "", "answer": "Seventy-two."}
main.py only runs a command after checking it against that list, so the AI can't do
anything you couldn't say yourself (and never goodnight or your `run` commands).

Providers are tried in the order of [ai] providers; one without an API key is skipped.
Keys come from an environment variable or the macOS Keychain (./run.sh --set-key <provider>),
never from config.toml.
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request

ENV_KEYS = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
# Providers that speak the OpenAI chat format (Ollama will join these later).
OPENAI_STYLE = {"openai": "https://api.openai.com/v1", "deepseek": "https://api.deepseek.com"}
SCHEMA = {
    "type": "object",
    "properties": {"command": {"type": "string"}, "answer": {"type": "string"}},
    "required": ["command", "answer"],
    "additionalProperties": False,
}


def keychain_service(provider: str) -> str:
    return f"homebase-{provider}"


def api_key(provider: str) -> str:
    """Environment variable first, then the macOS Keychain. "" if there is none."""
    if os.environ.get(ENV_KEYS.get(provider, "")):
        return os.environ[ENV_KEYS[provider]]
    try:
        out = subprocess.run(["security", "find-generic-password", "-s", keychain_service(provider), "-w"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):   # not a Mac
        return ""


def store_key(provider: str, key: str) -> None:
    """Save an API key in the macOS Keychain. It goes over stdin (`security -i`), so it never
    shows up in the process list."""
    if provider not in ENV_KEYS:
        raise ValueError("unknown provider")
    if not 10 <= len(key) <= 300 or any(c.isspace() or c in "\"'\\" for c in key):
        raise ValueError("that doesn't look like an API key")
    cmd = f'add-generic-password -U -a homebase -s {keychain_service(provider)} -w "{key}"\n'
    out = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True, timeout=10)
    if out.returncode != 0 or out.stderr.strip():
        raise ValueError("the Keychain didn't accept it")


def ask(cfg: dict, system: str, text: str) -> dict | None:
    """Try each configured provider in order; {"command", "answer"} from the first that works."""
    for provider in cfg.get("providers", []):
        key = api_key(provider)
        if not key:
            print(f"  (AI: no API key for {provider}, skipping. Add one: ./run.sh --set-key {provider})")
            continue
        p = cfg.get(provider, {})
        try:
            if provider == "claude":
                reply = _claude(key, p, system, text, cfg.get("timeout", 15))
            elif provider in OPENAI_STYLE:
                reply = _openai_style(OPENAI_STYLE[provider], key, p, system, text, cfg.get("timeout", 15))
            else:
                print(f"  (AI: unknown provider {provider!r})")
                continue
            if reply is not None:
                return {"command": str(reply.get("command") or ""), "answer": str(reply.get("answer") or "")}
        except Exception as e:                     # network, auth, quota, bad JSON: try the next one
            print(f"  (AI: {provider} failed: {type(e).__name__}: {e})")
    return None


def _claude(key: str, p: dict, system: str, text: str, timeout: float) -> dict | None:
    import anthropic                               # optional: ./install.sh --claude
    client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1)
    response = client.beta.messages.create(
        model=p.get("model", "claude-opus-5-5"),
        max_tokens=2000,
        system=system,
        messages=[{"role": "user", "content": text}],
        output_config={"effort": p.get("effort", "low"), "format": {"type": "json_schema", "schema": SCHEMA}},
        # If this model declines a request, the API retries it on a fallback model by itself.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        return None
    return json.loads(next(b.text for b in response.content if b.type == "text"))


def _openai_style(base: str, key: str, p: dict, system: str, text: str, timeout: float) -> dict:
    body = {
        "model": p["model"],
        "max_tokens": 300,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
    }
    req = urllib.request.Request(f"{p.get('url', base)}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(json.load(r)["choices"][0]["message"]["content"])
