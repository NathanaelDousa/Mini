"""Tiny local HTTP endpoint: the web panel, the menu bar app, Stream Deck and scripts use it.

  GET  /          the web panel (one HTML file)
  GET  /status    {"paused": false, "commands": [...], "reminders": [...], "recent": [...], ...}
  POST /do        {"text": "work mode"}  -> {"heard": "work mode", "action": "custom", "target": "work"}
  POST /pause     {"paused": true}       -> turns the microphone off (and back on)
  GET  /settings  what the panel may edit (API keys only as "saved or not")
  POST /settings  {"settings": {...}, "commands": {...}} -> saved to config.local.toml, restarts
  POST /reminders/delete {"id": "..."}   POST /key {"provider": "deepseek", "key": "..."}
  POST /windows {"apps": ["Spotify"]} -> {"screens": 2, "apps": {"Spotify": 2}}: which display each is on
  POST /preview {"tts": "piper" | "kokoro", "voice": "af_heart"}  -> says a sample line in that voice
  POST /corrections {"heard": "and spotify", "meant": "open spotify"}  ("meant": "" forgets it)
  POST /memory {"add": "I like short answers"} | {"forget": "I like short answers"}
  POST /listen {"down": true | false}    push to talk: listening while the shortcut is held
  POST /call {"ignore": true}   "not in a call": the wake word comes back on (until that app lets go of the mic)
  POST /suggest {"q": "damrak 1", "near": "..."}  -> ["Damrak 1, Amsterdam, Netherlands", …] (Apple Maps)
  GET  /commands  everything you can say, per feature (the panel's Commands page)
  GET  /models?provider=deepseek  {"models": ["deepseek-flash", ...]}: the models it offers, for the panel
  GET  /modules   the installed skills: [{"name", "feature", "on", "label", "about", "settings", "kinds"}]
  GET  /health    [{"name": "Microphone", "ok": true, "detail": "...", "fix": "...", "open": "..."}, ...]
  GET  /setup     live mic level, the last loud sound (clap or not) and the last wake phrase heard
  POST /open {"url": "x-apple.systempreferences:..."}  -> opens that System Settings pane

Safety: by default it only listens on this Mac (127.0.0.1). Checking the Host header stops
websites from reaching it through DNS tricks, and requiring a JSON body for changes stops
them from sending commands through your browser. If you open it to other devices (e.g. your
phone over Tailscale), a token is required on every request except the panel page itself.
"""
from __future__ import annotations

import hmac
import urllib.parse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ai, health, settings, skills

LOCAL = {"127.0.0.1", "localhost", "::1"}
PANEL = Path(__file__).with_name("panel.html")


def client_host(host: str) -> str:
    """Where a client on this Mac should connect to reach a server bound to `host`."""
    return "127.0.0.1" if host in ("0.0.0.0", "::", "") else host


def start(app, host: str = "127.0.0.1", port: int = 8765, token: str = "") -> ThreadingHTTPServer:
    """Serve in a background thread. `app` has handle(text) -> Intent, status() -> dict and
    set_paused(bool)."""
    if host not in LOCAL and not token:
        raise SystemExit("[http] host is reachable from other devices, so set a token in config.toml.")

    class Handler(BaseHTTPRequestHandler):
        def refused(self, api: bool = True) -> bool:
            """Sends an error and returns True if this request isn't allowed."""
            # Blocks DNS-rebinding (evil.com resolving to 127.0.0.1) when we only listen locally.
            if host in LOCAL and self.headers.get("Host", "").rsplit(":", 1)[0].strip("[]") not in LOCAL:
                self.reply(403, {"error": "bad Host"})
                return True
            if api and token and not hmac.compare_digest(self.headers.get("X-Mini-Token", ""), token):
                self.reply(401, {"error": "bad or missing X-Mini-Token"})
                return True
            return False

        def handle_one_request(self):
            """Any unexpected error becomes a JSON 500 the panel can show, not a dropped connection."""
            try:
                super().handle_one_request()
            except Exception as e:
                import traceback
                traceback.print_exc()
                try:
                    self.reply(500, {"error": f"Mini hit a problem: {type(e).__name__}"})
                except Exception:
                    pass

        def do_GET(self):
            path = self.path.split("?")[0]          # "/?token=..." is still the panel
            if path in ("/", "/index.html"):
                if not self.refused(api=False):
                    self.reply(200, PANEL.read_bytes(), "text/html; charset=utf-8")
            elif path == "/status":
                if not self.refused():
                    self.reply(200, app.status())
            elif path == "/settings":
                if not self.refused():
                    self.reply(200, app.settings())
            elif path == "/models":
                if not self.refused():
                    query = urllib.parse.parse_qs(self.path.partition("?")[2])
                    provider = query.get("provider", [""])[0] if app.on("ai") and "ai" in settings.FEATURES else ""
                    self.reply(200, {"models": ai.models(app.cfg.get("ai", {}), provider)})   # AI off: none asked
            elif path == "/modules":
                if not self.refused():
                    self.reply(200, {"modules": app.modules()})
            elif path == "/commands":
                if not self.refused():
                    self.reply(200, {"features": app.command_list()})
            elif path == "/health":
                if not self.refused():
                    self.reply(200, {"checks": health.checks(app)})
            elif path == "/setup":
                if not self.refused():
                    self.reply(200, app.live)
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self):
            if self.path not in ("/do", "/pause", "/settings", "/reminders/delete", "/key", "/preview", "/suggest", "/windows", "/open", "/corrections", "/listen", "/memory", "/call"):
                return self.reply(404, {"error": "unknown address"})
            # A browser page can't send JSON to another site without a CORS preflight, which we
            # never answer, so a website can't fire commands through your browser.
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self.reply(415, {"error": "send JSON"})
            if self.refused():
                return
            try:
                if int(self.headers.get("Content-Length", 0)) > 100_000:
                    return self.reply(413, {"error": "too big (max 100 KB)"})
                length = max(0, int(self.headers.get("Content-Length", 0)))
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self.reply(400, {"error": "body must be a JSON object"})
            if self.path == "/pause":
                app.set_paused(bool(body.get("paused")))
                return self.reply(200, {"paused": bool(body.get("paused"))})
            if self.path == "/call":                # {"ignore": true}: "not in a call", wake word back on
                if body.get("ignore"):
                    app.ignore_call()
                return self.reply(200, {"call": app.in_call})
            if self.path == "/listen":              # push to talk: {"down": true}, then {"down": false}
                app.set_ptt(bool(body.get("down")))
                return self.reply(200, {"down": bool(body.get("down"))})
            if self.path == "/reminders/delete":
                if not (rem := skills.BY_ACTION.get("remind")):
                    return self.reply(404, {"error": "reminders aren't installed"})
                return self.reply(200, {"deleted": rem.store.remove(str(body.get("id", "")))})
            try:                                    # errors here are messages for the panel
                if self.path == "/settings":
                    app.save_settings(body)
                    return self.reply(200, {"saved": True, "restarting": True})
                if self.path == "/memory":           # {"add": "I like short answers"} or {"forget": "..."}
                    if not (mem := skills.BY_ACTION.get("remember")):
                        raise ValueError("Memory isn't installed")
                    return self.reply(200, {"memory": mem.change(app, body)})
                if self.path == "/corrections":
                    return self.reply(200, {"corrections": app.correct(body.get("heard", ""), body.get("meant", ""))})
                if self.path == "/suggest":           # address suggestions: only with the maps skill
                    maps = skills.BY_ACTION.get("traffic")
                    return self.reply(200, {"suggestions": maps.suggest_places(app, str(body.get("q", "")), str(body.get("near", "")))
                                            if maps else []})
                if self.path == "/preview":
                    app.preview(str(body.get("tts", "")), str(body.get("voice", "")))
                    return self.reply(200, {"played": True})
                if self.path == "/windows":
                    return self.reply(200, app.window_screens(body.get("apps")))
                if self.path == "/open":         # only System Settings panes: never any URL or file
                    url = str(body.get("url", ""))
                    if not url.startswith(health.PRIVACY) or not url[len(health.PRIVACY):].isalpha():
                        raise ValueError("can only open System Settings")
                    app.mac.open_path(url)
                    return self.reply(200, {"opened": True})
                if self.path == "/key":
                    ai.store_key(str(body.get("provider", "")), str(body.get("key", "")))
                    return self.reply(200, {"saved": True})
            except ValueError as e:
                return self.reply(400, {"error": str(e)})
            text = str(body.get("text", "")).strip()
            if not text:
                return self.reply(400, {"error": "empty text"})
            intent = app.handle(text)
            self.reply(200, {"heard": text, "action": intent.action, "target": intent.target})

        def reply(self, code: int, body, content_type: str = "application/json") -> None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")   # an updated panel shows on the next load
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args) -> None:   # keep the console/log quiet
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
