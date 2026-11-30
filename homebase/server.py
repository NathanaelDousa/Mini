"""Tiny local HTTP endpoint so other things can run commands: Stream Deck, scripts, a phone page.

  POST /do   Content-Type: application/json   {"text": "work mode"}
  ->   {"heard": "work mode", "action": "custom", "target": "work"}

Safety: by default it only listens on this Mac (127.0.0.1). Requiring a JSON body and checking
the Host header stop websites in your browser from sending commands to it. If you open it to
other devices (e.g. your phone over Tailscale), a token is required.
"""
from __future__ import annotations

import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCAL = {"127.0.0.1", "localhost", "::1"}


def client_host(host: str) -> str:
    """Where a client on this Mac should connect to reach a server bound to `host`."""
    return "127.0.0.1" if host in ("0.0.0.0", "::", "") else host


def start(handle, host: str = "127.0.0.1", port: int = 8765, token: str = "") -> ThreadingHTTPServer:
    """Serve in a background thread. `handle(text)` runs a command and returns an Intent."""
    if host not in LOCAL and not token:
        raise SystemExit("[http] host is reachable from other devices, so set a token in config.toml.")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/do":
                return self.reply(404, {"error": "use POST /do"})
            # A browser page can't fake these without a CORS preflight, which we never answer.
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self.reply(415, {"error": "send JSON: {\"text\": \"...\"}"})
            # Blocks DNS-rebinding (evil.com resolving to 127.0.0.1) when we only listen locally.
            if host in LOCAL and self.headers.get("Host", "").rsplit(":", 1)[0].strip("[]") not in LOCAL:
                return self.reply(403, {"error": "bad Host"})
            if token and not hmac.compare_digest(self.headers.get("X-Homebase-Token", ""), token):
                return self.reply(401, {"error": "bad or missing X-Homebase-Token"})
            try:
                length = min(int(self.headers.get("Content-Length", 0)), 10_000)
                text = str(json.loads(self.rfile.read(length) or b"{}").get("text", "")).strip()
            except (ValueError, AttributeError):
                return self.reply(400, {"error": "body must be JSON like {\"text\": \"work mode\"}"})
            if not text:
                return self.reply(400, {"error": "empty text"})
            intent = handle(text)
            self.reply(200, {"heard": text, "action": intent.action, "target": intent.target})

        def reply(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args) -> None:   # keep the console/log quiet
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
