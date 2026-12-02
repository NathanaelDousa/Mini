"""Plain checks: HTTP endpoint"""
from common import *  # noqa: F401,F403

# ── HTTP endpoint ──
import json
import socket
import urllib.error
import urllib.request

from mini import server
from mini.main import send

a = Assistant(load_config(), dry_run=True)
srv = server.start(a, port=0)
port = srv.server_address[1]
check("http: runs a command", post(port, b'{"text": "work mode"}', JSON),
      (200, {"heard": "work mode", "action": "custom", "target": "work"}))
check("http: refuses non-JSON (browser forms)", post(port, b'text=goodnight', {})[0], 415)
check("http: refuses foreign Host (DNS rebinding)", post(port, b'{"text": "x"}', {**JSON, "Host": "evil.com"})[0], 403)
check("http: refuses bad JSON", post(port, b'{nope', JSON)[0], 400)



code, body = get(port, "/status")
st = json.loads(body)
check("http: status lists commands and what was just heard",
      (code, "work" in [c["name"] for c in st["commands"]], st["recent"][-1].get("said") is not None), (200, True, True))
check("http: panel page is served", (get(port, "/")[0], b"<title>Mini</title>" in get(port, "/")[1]), (200, True))
check("http: status refuses foreign Host", get(port, "/status", {"Host": "evil.com"})[0], 403)
req = urllib.request.Request(f"http://127.0.0.1:{port}/pause", data=b'{"paused": true}', headers=JSON)
urllib.request.urlopen(req).read()
check("http: pause turns the mic off", (a.paused, json.loads(get(port, "/status")[1])["paused"]), (True, True))
a.set_paused(False)
check("--do sends to the running Mini", send({"http": {"port": port}}, "chill")["target"], "chill")
code, body = get(port, "/health")
names = [c["name"] for c in json.loads(body)["checks"]] if code == 200 else []
check("http: health lists the checks", ("Microphone" in names, "Accessibility" in names, "Disk" in names), (True, True, True))
check("http: health never shows a key", any(k in body for k in (b"sk-", b"api_key")), False)
check("http: setup gives the live mic state", {"level", "sound", "wake"} <= set(json.loads(get(port, "/setup")[1])), True)
for url, want in [("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone", 200),
                  ("file:///etc/passwd", 400), ("x-apple.systempreferences:com.apple.preference.security?Privacy_X;rm", 400)]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/open", data=json.dumps({"url": url}).encode(), headers=JSON)
    try:
        code = urllib.request.urlopen(req).status
    except urllib.error.HTTPError as e:
        code = e.code
    check(f"http: /open only opens System Settings ({url[:30]}…)", code, want)
a.watch(np.array([[0], [16384]], dtype=np.int16), types.SimpleNamespace(last_sound=(0.6, 20, 0.8, True)))
check("setup: level and last clap", (a.live["level"], a.live["sound"]["clap"]), (0.5, True))
a.watch_wake({"result": [{"word": "hey", "conf": 1.0}, {"word": "mini", "conf": 0.83}]})
check("setup: wake word confidence", a.live["wake"]["conf"], 0.83)
srv.shutdown()

srv = server.start(a, port=0, token="s3cret")
port = srv.server_address[1]
check("http: token required when set", post(port, b'{"text": "chill"}', JSON)[0], 401)
check("http: right token works", post(port, b'{"text": "chill"}', {**JSON, "X-Mini-Token": "s3cret"})[0], 200)
check("http: status needs the token too", get(port, "/status")[0], 401)
check("http: the panel page itself doesn't", get(port, "/")[0], 200)
check("http: panel opens with ?token=... (for other devices)", get(port, "/?token=s3cret")[0], 200)
srv.shutdown()
try:
    server.start(a, host="0.0.0.0", port=0)
    check("http: open to network without token is refused", "started", "refused")
except SystemExit:
    check("http: open to network without token is refused", "refused", "refused")

srv = server.start(Assistant(load_config(), dry_run=True), port=0)
code, body = get(srv.server_address[1], "/modules")
mods = {m["name"]: m for m in json.loads(body)["modules"]} if code == 200 else {}
check("http: GET /modules lists each skill with its settings", (code, mods.get("news", {}).get("kinds"), "maps" in mods),
      (200, {"news": {"feeds": "lines"}}, True))
check("settings: kinds for the panel", [settings.kind(r) for r in (str, int, bool, [str], ("a", "b"), settings.CLOCK)],
      ["text", "number", "switch", "lines", ["a", "b"], "text"])
srv.shutdown()

# The panel's script must at least parse (checked with Node when it's installed, e.g. on CI).
import re, shutil, subprocess
if shutil.which("node"):
    js = re.findall(r"<script[^>]*>(.*?)</script>", server.PANEL.read_text(), re.S)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write("\n".join(js))
    out = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
    check("panel: its JavaScript parses", out.stderr.strip().splitlines()[-1:] if out.returncode else [], [])
else:
    print("  (no node: the panel's JavaScript isn't checked)")

finish()
