"""Optional AI brain: questions ("ask ...") and anything Mini didn't understand.

The AI gets what you said plus the commands Mini knows, and replies with JSON:
    {"command": "pause the music", "answer": ""}   or   {"command": "", "answer": "Seventy-two."}
main.py only runs a command after checking it against that list, so the AI can't do
anything you couldn't say yourself (and never goodnight or your `run` commands).

Providers are tried in the order of [ai] providers; one without an API key is skipped. Each is a
module (mini/skills/ollama, claude, openai, deepseek); one that isn't installed is skipped too.
Ollama runs the model on this Mac: no key, nothing leaves the machine.
Keys come from an environment variable or the macOS Keychain (./run.sh --set-key <provider>),
never from config.toml.
"""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import subprocess
import urllib.request

SCHEMA = {
    "type": "object",
    "properties": {"command": {"type": "string"}, "answer": {"type": "string"}},
    "required": ["command", "answer"],
    "additionalProperties": False,
}


def providers() -> dict:
    """{name: module} for the AI providers that are installed."""
    from .skills import SKILLS
    return {s.NAME: s for s in SKILLS if s.chat}


def ready(provider: str) -> bool:
    """Can it answer: running (Ollama) or its key saved. Never the key itself."""
    m = providers().get(provider)
    return bool(m and (m.ready() if m.ready else api_key(provider)))


def keychain_service(provider: str) -> str:
    return f"mini-{provider}"


def api_key(provider: str) -> str:
    """Environment variable first, then the macOS Keychain. "" if there is none."""
    env = getattr(providers().get(provider), "KEY", "")
    if env and os.environ.get(env):
        return os.environ[env]
    # Before the rename, keys were saved as "homebase-<provider>": still read those.
    for service in (keychain_service(provider), f"homebase-{provider}"):
        try:
            out = subprocess.run(["security", "find-generic-password", "-s", service, "-w"],
                                 capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):   # not a Mac
            return ""
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return ""


def store_key(provider: str, key: str) -> None:
    """Save an API key in the macOS Keychain. It goes over stdin (`security -i`), so it never
    shows up in the process list."""
    if not getattr(providers().get(provider), "KEY", ""):
        raise ValueError("unknown provider")
    if not 10 <= len(key) <= 300 or any(c.isspace() or c in "\"'\\" for c in key):
        raise ValueError("that doesn't look like an API key")
    cmd = f'add-generic-password -U -a mini -s {keychain_service(provider)} -w "{key}"\n'
    out = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True, timeout=10)
    if out.returncode != 0 or out.stderr.strip():
        raise ValueError("the Keychain didn't accept it")


def ask(cfg: dict, system: str, text: str | list[dict], max_tokens: int = 300, on_usage=None,
        on_answer=None) -> dict | None:
    """Try each configured provider in order; {"command", "answer"} from the first that works.
    `text` is what you said, or a conversation: [{"role": "user" | "assistant", "content": ...}, ...]
    ending with the user. Token use is printed when the provider reports it, and passed to
    on_usage(provider, tokens_in, tokens_out). With `on_answer`, the answer streams: it gets the
    answer so far as it's written (only when "command" came first and is empty)."""
    messages = [{"role": "user", "content": text}] if isinstance(text, str) else text
    on_text = None
    if on_answer:
        on_text = lambda so_far: (a := partial_answer(so_far)) is not None and on_answer(a)
    installed = providers()
    for provider in cfg.get("providers", []):
        m = installed.get(provider)
        if not m:
            print(f"  (AI: {provider} isn't installed, skipping. Add it: ./install.sh)")
            continue
        key = api_key(provider) if m.KEY else ""
        if m.KEY and not key:
            print(f"  (AI: no API key for {provider}, skipping. Add one: ./run.sh --set-key {provider})")
            continue
        try:
            reply, used = m.chat(key, cfg.get(provider, {}), system, messages, max_tokens, cfg.get("timeout", 15), on_text)
            if used:
                print(f"  (AI: {provider} used {used[0]} tokens in, {used[1]} out)")
                if on_usage:
                    on_usage(provider, used[0] or 0, used[1] or 0)
            if reply is not None:
                return {"command": str(reply.get("command") or ""), "answer": str(reply.get("answer") or "")}
        except Exception as e:                     # network, auth, quota, bad JSON: try the next one
            print(f"  (AI: {provider} failed: {type(e).__name__}: {e})")
    return None


def partial_answer(so_far: str) -> str | None:
    """The "answer" from JSON that is still coming in, once "command" is complete and empty.
    None while that isn't known yet (or never: then the answer is spoken when it's all there)."""
    command = re.search(r'"command"\s*:\s*"((?:[^"\\]|\\.)*)"', so_far)
    start = re.search(r'"answer"\s*:\s*"', so_far)
    if not command or command.group(1).strip() or not start:
        return None
    raw = re.match(r'(?:[^"\\]|\\.)*', so_far[start.end():]).group(0)
    for cut in range(len(raw), max(len(raw) - 6, -1), -1):   # a half-written escape ("\u00") at the end
        try:
            return json.loads(f'"{raw[:cut]}"')
        except ValueError:
            continue
    return None


class AnswerFeed:
    """Whole sentences of an answer that is still being written: the AI's thread calls update()
    with the answer so far, the voice speaks sentences() as each one is complete."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.text, self.sent = "", 0           # the answer so far; how much of it went to the voice
        self.started = threading.Event()       # set at the first sentence, or when it's over

    def update(self, text: str) -> None:
        if not text.startswith(self.text[:self.sent]):
            return                             # a second provider starting over: the first one spoke
        self.text = text
        ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", text)]
        if ends and ends[-1] > self.sent:
            self.q.put(text[self.sent:ends[-1]].strip())
            self.sent = ends[-1]
            self.started.set()

    def close(self) -> None:
        if rest := self.text[self.sent:].strip():
            self.q.put(rest)
            self.sent = len(self.text)
        self.q.put(None)
        self.started.set()

    def streamed(self) -> bool:
        return self.sent > 0

    def sentences(self):
        while (s := self.q.get()) is not None:
            yield s


def openai_style(base: str, key: str, p: dict, system: str, messages: list[dict], max_tokens: int,
                  timeout: float, on_text=None) -> tuple:
    body = {
        "model": p["model"],
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, *messages],
    }
    if on_text:
        body |= {"stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(f"{p.get('url', base)}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if on_text:                          # server-sent events: "data: {...}" lines, then "data: [DONE]"
            text, out = "", {}
            for line in r:
                line = line.decode().strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                chunk = json.loads(line[5:])
                out["usage"] = chunk.get("usage") or out.get("usage")
                for c in chunk.get("choices") or []:
                    text += (c.get("delta") or {}).get("content") or ""
                    on_text(text)
            out["choices"] = [{"message": {"content": text}}]
        else:
            out = json.load(r)
    u = out.get("usage")
    used = (u.get("prompt_tokens"), u.get("completion_tokens")) if u else None
    return reply_json(out["choices"][0]["message"]["content"]), used


def reply_json(text: str) -> dict:
    """The AI's JSON reply. JSON mode still sometimes sends it slightly broken (a stray quote,
    a missing value): then take "command" and "answer" out of it as they stand."""
    try:
        return json.loads(text)
    except ValueError:
        got = {k: m.group(1) for k in ("command", "answer")
               if (m := re.search(rf'"{k}"\s*:\s*"((?:[^"\\]|\\.)*)"', text))}
        if not got.get("answer") and not got.get("command"):
            raise ValueError(f"not JSON: {text[:200]!r}") from None
        return {k: json.loads(f'"{v}"') for k, v in got.items()}


def models(cfg: dict, provider: str) -> list[str]:
    """The models a provider offers, for the panel: from its API (the key stays here), else the ones Mini knows."""
    m = providers().get(provider)
    if not m:
        return []
    try:
        key = api_key(provider) if m.KEY else ""
        if key or not m.KEY:
            return m.models(key, cfg.get(provider, {})) or m.KNOWN
    except Exception as e:                     # offline, bad key, Ollama not running
        print(f"  (AI: couldn't list {provider}'s models: {type(e).__name__})")
    return m.KNOWN


def openai_models(base: str, key: str) -> list[str]:
    """The model names of an OpenAI-style API (GET /models)."""
    req = urllib.request.Request(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return sorted(m["id"] for m in json.load(r).get("data", []))
