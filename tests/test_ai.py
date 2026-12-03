"""Plain checks: AI (fake, conversation, the AI only gets, smooth talking, push to talk"""
from common import *  # noqa: F401,F403

# ── AI (fake providers, no network) ──
import http.server

from mini import ai

check("parse 'ask ...'", parse("ask how many frames is three seconds", PHRASES).action, "ask")
check("unknown text is a fallback guess", parse("how tall is the eiffel tower", PHRASES).fallback, True)
check("explicit open is not a fallback", parse("open banana", PHRASES).fallback, False)

cfg = load_config()
cfg["features"]["ai"] = True
a = Assistant(cfg, dry_run=True)
for cmd, ok in [("pause the music", True), ("what time is it", True), ("chill mode", True),
                ("goodnight", False), ("close everything", False), ("exports", False),   # exports has `run`
                ("open banana", False), ("remind me in five minutes to stretch", True),
                ("remind me to stretch", False), ("rm -rf /", False), ("ask something", False)]:
    check(f"AI may run {cmd!r}: {ok}", aimod.command_ok(a, cmd), ok)

said, ran = [], []
a.say = said.append
real_handle = a._handle
a._handle = lambda text, **kw: (ran.append(text), real_handle(text, **kw))[1]
for reply, want_said, want_ran in [
    ({"command": "pause the music", "answer": ""}, [], ["pause the music"]),
    ({"command": "goodnight", "answer": ""}, [cfg["assistant"]["not_understood"]], []),
    ({"command": "", "answer": "Seventy-two frames."}, ["Seventy-two frames."], []),
    (None, ["Sorry, I couldn't reach the AI."], []),
]:
    said.clear(); ran.clear()
    ai.ask = lambda c, s, t, *n, r=reply, **kw: r
    aimod.ask(a, "whatever")
    check(f"AI reply {reply} -> runs {want_ran}, says {want_said}", (ran, said), (want_ran, want_said))

said.clear()
asked = []
ai.ask = lambda c, s, t, **kw: asked.append(t) or {"command": "", "answer": "About 330 metres."}
real_handle("how tall is the eiffel tower")
check("not understood -> asks the AI", (asked, said), (["how tall is the eiffel tower"], ["About 330 metres."]))
cfg["features"]["ai"] = False
said.clear()
real_handle("how tall is the eiffel tower")
check("AI off -> can't find", said, ["I can't find how tall is the eiffel tower"])
grammar = grammar_phrases([], [], [p for s in a.skills_on("PHRASES") for p in s.PHRASES])
check("AI off: no AI words in the grammar, no providers in /status",
      ([p for p in grammar if p.startswith(("ask", "question", "let's talk", "talk to me"))], a.status()["ai"]), ([], []))

# AI mode "always": the AI hears everything first, but commands still work without it.
cfg["features"]["ai"], cfg["ai"]["mode"] = True, "always"
for text, reply, want_asked, want_ran in [
    ("stop that racket", {"command": "pause the music", "answer": ""}, True, ["stop that racket", "pause the music"]),
    ("what time is it", None, True, ["what time is it"]),                 # no AI: handled offline
    ("what time is it", {"command": "", "answer": ""}, True, ["what time is it"]),   # AI made nothing of it
    ("goodnight", {"command": "", "answer": "nope"}, False, ["goodnight"]),          # never goes to the AI
]:
    said.clear(); ran.clear(); asked.clear()
    ai.ask = lambda c, s, t, *n, r=reply, **kw: asked.append(t) or r
    a.handle(text)
    check(f"AI always: {text!r} (AI says {reply}) -> asked {want_asked}, ran {want_ran}",
          (bool(asked), ran, len(asked)), (want_asked, want_ran, int(want_asked)))
said.clear()
ai.ask = lambda c, s, t, **kw: None
a.handle("what time is it")
check("AI always, no AI: 'what time is it' answered offline", said[0].startswith("It is"), True)
cfg["ai"]["mode"] = "fallback"

# The AI may ask one question back; voice then listens for the answer, with the context.
replies = iter([{"command": "", "answer": "Which mode do you mean?"}, {"command": "chill mode", "answer": ""}])
asked.clear(); said.clear(); ran.clear()
ai.ask = lambda c, s, t, **kw: asked.append(t) or next(replies)
a.q = __import__("queue").Queue()
answers = iter(["the relaxed one", ""])                     # then silence
a.hear = lambda audio, *_, **__: next(answers)
a.handle_and_follow_up("let's go into too much")
check("AI asks back -> it listens and sends the answer with context",
      ("Which mode do you mean?" in asked[1] and asked[1].endswith("the relaxed one")), True)
check("...and then runs what the AI picked", ran[-1], "chill mode")
check("...and stops listening after that", a.ai_question, None)
# Plain commands first don't use up the AI's questions: "Want to hear them?" "yes please" still reaches it.
replies = iter([{"command": "", "answer": "There are five more. Want to hear them?"}, {"command": "", "answer": "Four: petrol prices drop."}])
asked.clear(); said.clear()
answers = iter(["what time is it", "is that it", "yes please", ""])
a.hear = lambda audio, *_, **__: next(answers)
a.handle_and_follow_up("what time is it")
check("AI asks back after two plain commands -> 'yes please' goes to the AI",
      (len(asked), said[-1]), (2, "Four: petrol prices drop."))
for text in ["let's go into chill mode", "switch to work mode", "turn on edit mode", "start stream mode"]:
    check(f"mode said naturally: {text!r}", parse(text, a.phrases).action, "custom")

# ── conversation ("let's talk"): small history, short prompt, same safety ──
from mini import main as hb
calls = []
def fake_ask(reply):
    return lambda c, s, msgs, max_tokens=300, **kw: calls.append((s, [dict(m) for m in msgs] if isinstance(msgs, list) else msgs, max_tokens)) or reply
for text in ["let's talk", "lets chat", "talk to me", "conversation mode"]:
    check(f"parse {text!r} -> talk", parse(text, a.phrases).action, "talk")
for text in ["that's all", "bye", "goodbye", "stop talking"]:
    check(f"parse {text!r} -> cancel", parse(text, a.phrases).action, "cancel")
cfg["features"]["ai"] = False
said.clear()
a.handle("let's talk")
check("talk with AI off -> not understood", (a.talk, said), (None, [cfg["assistant"]["not_understood"]]))
cfg["features"]["ai"] = True
a.handle("let's talk")
check("let's talk -> conversation starts", a.talk is not None, True)
calls.clear(); said.clear()
ai.ask = fake_ask({"command": "", "answer": "A prime lens has one focal length."})
a.handle("what is a prime lens")
system, msgs, max_tokens = calls[0]
check("talk: short prompt, no app or menu list", ("Apps:" in system, "Commands:" in system, len(system) < 800), (False, False, True))
check("talk: history and a token cap are sent", (msgs, max_tokens), ([{"role": "user", "content": "what is a prime lens"}], aimod.ANSWER_LENGTH["normal"][2]))
check("talk: answer spoken", said, ["A prime lens has one focal length."])
a.handle("and a zoom lens")
check("talk: the next turn carries the history", [m["role"] for m in calls[1][1]], ["user", "assistant", "user"])
calls.clear()
a.handle("what time is it")
check("talk: a real command runs locally, no tokens", (calls, a.talk is not None), ([], True))
for i in range(10):                                   # long turns: trimmed, older ones folded into a summary
    a.handle(f"tell me something long number {i} " + "blah " * 60)
h = a.talk["history"]
check("talk: history trimmed by count and characters",
      (len(h) <= aimod.TALK_KEEP, sum(len(m["content"]) for m in h) <= aimod.TALK_CHARS, h[0]["role"]), (True, True, "user"))
check("talk: older turns become a short summary", 0 < len(a.talk["summary"]) <= aimod.TALK_SUMMARY, True)
check("talk: summary goes in the prompt", a.talk["summary"][-20:] in aimod.talk_prompt(a), True)
check("talk: never written to disk", any(e.get("talk") for e in a.state["recent"]), False)
ran.clear()
ai.ask = fake_ask({"command": "pause the music", "answer": ""})
a.handle("could you shush the tunes")
check("talk: AI command that passes ai_command_ok runs", ran[-1], "pause the music")
ran.clear(); calls.clear()
ai.ask = fake_ask({"command": "goodnight", "answer": ""})
a.handle("turn everything off for the night")
check("talk: AI can't run goodnight (asks once with the full list, still refused)",
      (ran, len(calls), "Apps:" in calls[1][0]), (["turn everything off for the night"], 2, True))
for end in ["thanks", "that's all", "stop", "goodbye"]:
    a.handle("let's talk")
    a.handle(end)
    check(f"talk: {end!r} ends it and clears the history", a.talk, None)
a.handle("let's talk")
a.talk["last"] -= aimod.TALK_IDLE + 1
check("talk: forgotten after 2 minutes idle", aimod.talking(a), False)
heard = iter(["what is a gimbal", "and is it heavy", ""])   # then silence
a.hear = lambda audio, *_, **__: next(heard)
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "It steadies the camera."})
a.handle_and_follow_up("let's talk")
check("talk: listens without the wake word until silence", (len(calls), a.talk), (2, None))
asked_how = []
heard = iter(["is it heavy", ""])
a.hear = lambda audio, seconds=0, commands_only=False: asked_how.append(commands_only) or next(heard)
calls.clear()
a.handle_and_follow_up("what is a gimbal")
check("follow-up: after an AI answer a question goes to the AI too, with the answer as context",
      (asked_how, len(calls), "you answered" in calls[-1][1]), ([False, False], 2, True))
waits = []
a.hear = lambda audio, seconds=0, commands_only=False: waits.append(seconds) or ""
a.cfg["listen"].update(answer_seconds=15, more_seconds=3)
a.handle_and_follow_up("what is a gimbal")
check("follow-up: [listen] answer_seconds after an answer", waits, [15])
waits.clear(); a.cfg["listen"]["answer_seconds"] = 0
a.handle_and_follow_up("what is a gimbal")
check("follow-up: answer_seconds = 0 doesn't listen after an answer", waits, [])
a.cfg["listen"].update(answer_seconds=8, more_seconds=5)
for length, told, cap in [("short", "one short sentence", 200), ("detailed", "up to five sentences", 600)]:
    a.cfg["ai"]["answer_length"] = length
    calls.clear()
    a.handle("what is a gimbal")
    check(f"answer length {length}: told and capped", (told in calls[-1][0], calls[-1][2]), (True, cap))
a.cfg["ai"].pop("answer_length")
a.hear = lambda audio, seconds=0, commands_only=False: asked_how.append(commands_only) or next(heard)
heard = iter(["yes please", ""])
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "I can open the News app if you'd like."})
a.handle_and_follow_up("what's new in films")
check("follow-up: 'yes please' to an AI offer goes back to the AI, with its offer",
      (len(calls), "News app" in calls[-1][1]), (2, True))
heard = iter(["yeah", ""])
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "The Eiffel Tower is about 330 metres tall."})
a.handle_and_follow_up("how tall is the eiffel tower")
check("follow-up: a stray 'yeah' after a plain answer (no offer) stays here", len(calls), 1)
heard = iter(["yes", ""])
calls.clear()
ai.ask = fake_ask({"command": "", "answer": "Want me to open the News app?"})
a.handle_and_follow_up("what's new in films")
check("follow-up: 'yes' to an AI offer asked as a question goes back to the AI",
      (len(calls), "News app" in calls[-1][1]), (2, True))
check("offer: what counts as an offer",
      [bool(aimod.OFFER.search(s)) for s in ["I can open it if you'd like.", "Shall I set a timer?", "Want me to play it?",
                               "Would you like me to read it?", "It's 330 metres tall.", "I can't tell."]],
      [True, True, True, True, False, False])
ai.ask = lambda c, s, t, **kw: None
a.handle("let's talk"); said.clear()
a.handle("why is the sky blue")
check("talk: no AI reachable -> says so and ends", (said, a.talk), (["Sorry, I couldn't reach the AI, so I can't talk right now."], None))

m = Assistant(load_config(), dry_run=True)
# ── the AI only gets what fits (tokens) ──
small, big = aimod.ai_prompt(m, "how are you"), aimod.ai_prompt(m, "")
check("AI prompt: small talk sends no app list", "Adobe" not in small.split("Apps:")[1].split("\n")[0], True)
check(f"AI prompt: {len(small)} chars for small talk, under 2000", len(small) < 2000, True)

# ── smooth talking: streamed answers, cutting in, timing ──
from types import SimpleNamespace
from mini.voice import Voice
st = Assistant(load_config(), dry_run=True)
st.cfg.setdefault("ai", {})["providers"] = ["deepseek"]
st.cfg.setdefault("features", {})["ai"] = True
spoken = []
st.mac.say = lambda text: spoken.extend([text] if isinstance(text, str) else list(text))
def streaming_ask(cfg, system, text, max_tokens=300, on_usage=None, on_answer=None):
    for so_far in ["Paris is", "Paris is the capital. It has", "Paris is the capital. It has two million people."]:
        on_answer(so_far)
    return {"command": "", "answer": "Paris is the capital. It has two million people."}
ai.ask = streaming_ask
aimod.ask(st, "what is the capital of france")
check("streamed answer: spoken once, sentence by sentence", spoken, ["Paris is the capital.", "It has two million people."])
ai.ask = lambda *args, **kw: None

fake = SimpleNamespace(wake_phrase="hey mini", min_conf=0.9)
res = lambda *ws, conf=1.0: {"result": [{"word": w, "conf": conf} for w in ws]}
check("cut in: stop / hey mini / unsure / Mini's own word", [
    Voice.cut_in(fake, res("stop")), Voice.cut_in(fake, res("hey", "mini")), Voice.cut_in(fake, res("stop", conf=0.5)),
    Voice.cut_in(fake, res("stop"), "Stopping the music."), Voice.cut_in(fake, res("hey", "mini"), "Stop.")],
    ["stop", "hey mini", "", "", "hey mini"])

hushed = Mac("Daniel", dry_run=False)
played = []
def play_then_cut(cmd):
    played.append(cmd[-1])
    hushed.hush.set()                     # you cut in during the first sentence
hushed._stoppable = play_then_cut
hushed.say(iter(["First.", "Second.", "Third."]))
check("cut in: the rest isn't said", played, ["First."])

st.timing = {"spoke": 100.0, "waited": 0.5, "heard": 100.7, "ai": 100.8, "ai_first": 101.6, "sound": 101.9}
st.report_timing("what is the capital of france")
e = st.latency[-1]
check("timing: where the time went", (e["total"], e["silence"], e["reading"], e["ai"], e["mini"]), (1.9, 0.5, 0.2, 0.8, 0.4))

# ── push to talk ──
import queue
pt = Assistant(load_config(), dry_run=True)
pt.q = queue.Queue()
for _ in range(5):
    pt.q.put(np.zeros((BLOCK, 1), np.int16))
pt.voice = SimpleNamespace(set_of_the_moment=lambda phrases: None)
got_audio, ran = [], []
pt.hear = lambda audio, seconds=0, commands_only=False: got_audio.append(len(audio)) or "what time is it"
pt.handle_and_follow_up = lambda text: ran.append(text)
pt.set_ptt(True)
threading.Timer(0.3, pt.set_ptt, [False]).start()
pt.push_to_talk([b"first"])
check("push to talk: records while held, then runs it once", (got_audio[0] >= 6, ran, pt.ptt.is_set()),
      (True, ["what time is it"], False))

# ── a slightly broken JSON reply still gets through ──
check("reply: plain JSON", ai.reply_json('{"command": "", "answer": "Hi."}'), {"command": "", "answer": "Hi."})
check("reply: broken JSON, answer kept", ai.reply_json('{"command": "", "answer": "It\'s cold, \\"brr\\".", "mood": }'),
      {"command": "", "answer": 'It\'s cold, "brr".'})
try:
    ai.reply_json("sorry, no")
    check("reply: no JSON at all is an error", False, True)
except ValueError:
    check("reply: no JSON at all is an error", True, True)

finish()
