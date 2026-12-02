"""The Ollama provider module: no key needed, and its models are the ones you pulled."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

import http.server
from mini import ai
from mini.skills import ollama


class FakeTags(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"models": [{"name": "llama3.2:3b"}, {"name": "gemma3:4b"}]}).encode())

    def log_message(self, *_):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeTags)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}"
check("ollama: running, and its models", (ollama.ready(url), ai.models({"ollama": {"url": url}}, "ollama")),
      (True, ["gemma3:4b", "llama3.2:3b"]))
srv.shutdown()
check("ollama: needs no key", ollama.KEY, "")
finish()
