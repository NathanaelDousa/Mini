"""Plain checks: control inside apps"""
from common import *  # noqa: F401,F403

cfg = load_config()
cfg["features"]["ai"] = True
a = Assistant(cfg, dry_run=True)
said = []
a.say = said.append
# ── control inside apps: menus of the app in front, Apple Shortcuts ──
from mini import menus, settings
ITEMS = [["Premiere Pro", "Settings…", "Export..."], ["File", "Save"], ["File", "Export", "Media…"],
         ["File", "Export", "Captions…"], ["File", "Export", "Quick Export as PNG"], ["Edit", "Delete"], ["Edit", "Select All"],
         ["Clip", "Speed/Duration…"], ["File", "Close Project"]]
real_front = menus.front_menus
menus.front_menus = lambda max_age=5, ask=False: ("Premiere Pro", ITEMS)
clicked, shortcuts_ran = [], []
a.click_menu = clicked.append
a.mac.run_shortcut = shortcuts_ran.append
a.shortcuts = ["Add Artwork", "Morning Lights"]
cfg["ai"]["mode"] = "fallback"
for text, want_click, want_said in [
    ("save", ["File", "Save"], []),
    ("export media", ["File", "Export", "Media…"], []),                 # just the item's words
    ("click speed duration", ["Clip", "Speed/Duration…"], []),
    ("click delete", ["Edit", "Delete"], []),                            # exact name you said: no question
    ("click close the project", None, ["Close Project, in Premiere Pro? Say yes to confirm."]),   # fuzzy + risky
]:
    clicked.clear(); said.clear()
    a.handle(text)
    check(f"menus: {text!r} -> clicks {want_click}, says {want_said}", (clicked[:1] or [None])[0], want_click)
    check(f"menus: {text!r} says {want_said}", said, want_said)
clicked.clear(); said.clear()
a.handle("yes")
check("menus: 'yes' clicks what it asked about", clicked, [["File", "Close Project"]])
a.handle("yes")
check("menus: a second 'yes' does nothing (and stays quiet)", (clicked, said), ([["File", "Close Project"]], []))
a.handle("click close the project"); clicked.clear()
a.handle("what time is it"); a.handle("yes")
check("menus: another command in between cancels the question", clicked, [])
said.clear(); clicked.clear()
a.handle("click export")
check("menus: a submenu's name lists its items (not the app menu's Settings > Export)",
      (said, clicked), (["Export: Media, Captions, Quick Export as PNG. Which one?"], []))
a.handle("captions")
check("menus: ...then your answer picks one", clicked, [["File", "Export", "Captions…"]])
clicked.clear(); a.handle("click quick export")
check("menus: the start of a long name is enough", clicked, [["File", "Export", "Quick Export as PNG"]])
check("AI may click a menu item that exists", a.ai_command_ok("click file > export > media…"), True)
check("AI may not click one that doesn't", a.ai_command_ok("click file > format hard drive"), False)
said.clear(); clicked.clear()
a.handle_unlocked("click edit > delete")
check("AI's risky pick still asks first", (said, clicked), (["Delete, in Premiere Pro? Say yes to confirm."], []))
a.pending_confirm = None
check("AI gets the front app's menus", "Premiere Pro" in a.ai_prompt() and "File > Export > Media…" in a.ai_prompt(), True)
for text in ["run shortcut add artwork", "run add artwork", "morning lights"]:
    shortcuts_ran.clear()
    a.handle(text)
    check(f"shortcuts: {text!r} runs it", shortcuts_ran, ["Add Artwork"] if "artwork" in text else ["Morning Lights"])
said.clear(); a.handle("shortcut make coffee")
check("shortcuts: unknown name says so", said, ["I can't find a shortcut called make coffee."])
said.clear(); shortcuts_ran.clear()
a.handle_unlocked("run shortcut add artwork")
check("AI's shortcut pick asks first", (said, shortcuts_ran), (["Run your shortcut Add Artwork? Say yes to confirm."], []))
a.handle("yes")
check("...and runs on yes", shortcuts_ran, ["Add Artwork"])
check("AI may run a shortcut that exists", (a.ai_command_ok("run shortcut add artwork"), a.ai_command_ok("run shortcut nope")), (True, False))
check("modes can run shortcuts",
      settings.check_commands({"x": {"say": "", "open": [], "phrases": [], "shortcuts": ["Add Artwork"]}}, {}, lambda n: True,
                              lambda n: n in a.shortcuts)["x"]["shortcuts"], ["Add Artwork"])
try:
    settings.check_commands({"x": {"shortcuts": ["Nope"]}}, {}, lambda n: True, lambda n: False)
    check("modes refuse unknown shortcuts", "accepted", "refused")
except ValueError:
    check("modes refuse unknown shortcuts", "refused", "refused")
menus.front_menus = real_front
for tts, voice in [("say", "Not A Voice"), ("espeak", ""), ("say", "Daniel; rm -rf ~")]:
    try:
        a.preview(tts, voice)
        check(f"voice preview refuses {tts!r} {voice!r}", "played", "refused")
    except ValueError:
        check(f"voice preview refuses {tts!r} {voice!r}", "refused", "refused")

importlib_ai = __import__("importlib").reload(ai)          # undo the fakes above
got = []


class FakeAPI(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append((self.path, self.headers["Authorization"],
                    json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        content = '{"command": "", "answer": "hi"}'
        sent = got[-1][2]
        if sent.get("stream"):                     # streamed: the answer in small pieces
            pieces = ['{"command": "", ', '"answer": "The latest is', ' V4. It came', ' out in May."}']
            self.send_response(200)
            self.end_headers()
            for piece in pieces:
                if self.path == "/api/chat":
                    self.wfile.write(json.dumps({"message": {"content": piece}, "done": False}).encode() + b"\n")
                else:
                    self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}).encode() + b"\n\n")
            if self.path == "/api/chat":
                self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "prompt_eval_count": 50, "eval_count": 12}).encode() + b"\n")
            else:
                self.wfile.write(b'data: {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 12}}\n\ndata: [DONE]\n\n')
            return
        body = json.dumps({"message": {"content": content}} if self.path == "/api/chat"     # Ollama
                          else {"choices": [{"message": {"content": content}}],
                                "usage": {"prompt_tokens": 120, "completion_tokens": 9}}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeAPI)
threading = __import__("threading")
threading.Thread(target=api.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{api.server_address[1]}"
ai.api_key = lambda p: {"deepseek": "sk-test"}.get(p, "")      # claude/openai: no key -> skipped
reply = ai.ask({"providers": ["claude", "openai", "deepseek"], "deepseek": {"model": "deepseek-chat", "url": url}},
               "system", "hello")
check("AI: skips providers without a key, uses the next", reply, {"command": "", "answer": "hi"})
check("AI: OpenAI-style request (path, key, JSON mode, model)",
      (got[0][0], got[0][1], got[0][2]["response_format"], got[0][2]["model"]),
      ("/chat/completions", "Bearer sk-test", {"type": "json_object"}, "deepseek-chat"))
check("AI: nothing configured -> None", ai.ask({"providers": ["openai"]}, "s", "t"), None)
got.clear()
reply = ai.ask({"providers": ["ollama"], "ollama": {"model": "llama3.2:3b", "url": url}}, "system", "hello")
check("AI: Ollama, no key needed", reply, {"command": "", "answer": "hi"})
check("AI: Ollama request (path, no key, schema, model, not streamed)",
      (got[0][0], got[0][1], got[0][2]["format"]["required"], got[0][2]["model"], got[0][2]["stream"]),
      ("/api/chat", None, ["command", "answer"], "llama3.2:3b", False))
CHAT = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello."}, {"role": "user", "content": "how are you"}]
for name, pc in [("ollama", {"model": "llama3.2:3b", "url": url}), ("deepseek", {"model": "deepseek-chat", "url": url})]:
    got.clear()
    ai.ask({"providers": [name], name: pc}, "system", CHAT, 150)
    body = got[0][2]
    check(f"AI: {name} gets the conversation history and the token cap",
          (body["messages"][1:], body.get("max_tokens", body.get("options", {}).get("num_predict"))), (CHAT, 150))
closed = socket.socket(); closed.bind(("127.0.0.1", 0)); dead = f"http://127.0.0.1:{closed.getsockname()[1]}"; closed.close()
reply = ai.ask({"providers": ["ollama", "deepseek"], "ollama": {"url": dead},
                "deepseek": {"model": "deepseek-chat", "url": url}}, "system", "hello")
check("AI: Ollama not running -> the next provider", reply, {"command": "", "answer": "hi"})
from mini.skills import ollama
check("AI: Ollama running? (fake server has no /api/tags; closed port)", (ollama.ready(url), ollama.ready(dead)), (False, False))
for name, pc in [("deepseek", {"model": "deepseek-chat", "url": url}), ("ollama", {"model": "llama3.2:3b", "url": url})]:
    feed, used = ai.AnswerFeed(), []
    reply = ai.ask({"providers": [name], name: pc}, "system", "hello", on_answer=feed.update,
                   on_usage=lambda *u: used.append(u))
    feed.close()
    check(f"AI: {name} streams the answer sentence by sentence",
          (list(feed.sentences()), reply["answer"], used), (["The latest is V4.", "It came out in May."],
                                                            "The latest is V4. It came out in May.", [(name, 50, 12)]))
api.shutdown()
ai.ask = lambda *args, **kw: None    # from here on no real AI: tests below must never reach the internet

check("AI: answer so far, once the command is known to be empty",
      [ai.partial_answer(t) for t in ['{"command": "', '{"command": "pause", "answer": "x',
                                      '{"command": "", "answer": "Hi. It\\u00', '{"command": "", "answer": "say \\"hi\\"']],
      [None, None, "Hi. It", 'say "hi"'])

finish()
