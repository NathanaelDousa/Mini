"""The DeepSeek provider module: its model list (a fake /models, no network) and the fallback."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403

import http.server
from mini import ai


class FakeModels(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path == "/models" and self.headers.get("Authorization") == "Bearer sk-test"
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(json.dumps({"data": [{"id": "deepseek-v4-pro"}, {"id": "deepseek-flash"}]}).encode())

    def log_message(self, *_):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeModels)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}"
real_key = ai.api_key
ai.api_key = lambda p: "sk-test" if p == "deepseek" else ""
check("models: from the provider's /models, with the key (never shown)",
      ai.models({"deepseek": {"url": url}}, "deepseek"), ["deepseek-flash", "deepseek-v4-pro"])
ai.api_key = lambda p: "sk-wrong"
check("models: a refused key -> the ones Mini knows", ai.models({"deepseek": {"url": url}}, "deepseek"),
      ["deepseek-flash", "deepseek-v4-pro"])
ai.api_key = lambda p: ""
check("models: no key -> the ones Mini knows", ai.models({}, "deepseek")[0], "deepseek-flash")
check("models: an unknown provider has none", ai.models({}, "evil"), [])
ai.api_key = real_key
srv.shutdown()
finish()
