"""The AI: questions ("ask how tall is the eiffel tower"), words Mini doesn't know, a "yes" to what the AI
offered, AI mode "always", and conversation mode ("let's talk"). The providers (ollama, claude, openai,
deepseek) and the model choice (aimodel) are modules of their own. Off or left out: Mini is fully offline.

What Mini's core keeps for the follow-up window, set here: a.ai_question (it asked something back),
a.last_answer (you may ask on about it) and a.talk (the conversation in progress)."""
from __future__ import annotations

import re
import threading
import time

from ... import ai
from ...commands import Intent, normalize, parse as parse_command

FEATURE = "ai"
HELP = ("AI", "Questions and conversation, by the AI you pick (off: fully offline)", "answer questions and talk",
        ["ask how many frames is three seconds", "let's talk", "use deepseek pro", "which ai are you using"])
ORDER = 5                      # "ask ..." before every other skill, as Mini's own rule was
STARTS = ["ask", "ask you", "question"]
PHRASES = [f"{s} [unk]" for s in STARTS] + ["let's talk", "let's chat", "talk to me", "conversation mode"]
ACTIONS = ["ask", "talk"]
FREE_TEXT = {"ask"}

# An AI answer that offers something: only then does a "yes" go back to the AI (not a stray "yeah").
OFFER = re.compile(r"\b(if you'?d like|if you want|want me to|shall i|should i|would you like)\b", re.I)
# Conversation ("let's talk"): only a small rolling history is sent, so a turn costs a few
# hundred tokens instead of the thousands of the full command/app/menu list.
TALK_KEEP = 6            # messages kept word for word (three back-and-forths)
TALK_CHARS = 1200        # ...and at most this many characters of them
TALK_SUMMARY = 300       # older questions folded into one line of at most this many characters
TALK_IDLE = 120          # seconds without a turn before the conversation is forgotten
TALK_END = {"thanks", "thank you", "thanks mini", "thank you mini", "stop", "that s all thanks"}
ANSWER_LENGTH = {"short": ("one short sentence", 200, 100),      # [ai] answer_length: (told, max tokens, in a conversation)
                 "normal": ("at most two short sentences", 300, 150),
                 "detailed": ("up to five sentences", 600, 400)}


def parse(t: str, guard: bool = True) -> Intent | None:
    if m := re.match(r"^(ask|question)( you)?\b\s*(.*)$", t):
        return Intent("ask", m.group(3))
    if t in {"let s talk", "let s chat", "lets talk", "lets chat", "talk to me", "conversation mode"}:
        return Intent("talk")
    return None


def first(a, text: str, intent: Intent) -> bool:
    """Before Mini's own rules: the conversation, and AI mode "always" (the AI hears everything first;
    goodnight, cancel and commands with `run` stay local). No AI reachable: Mini handles it offline."""
    talk = intent.action == "talk" or talking(a)
    if talk and converse(a, text, intent):
        return True
    from ...main import LOCAL_ONLY             # not at load: main needs every skill loaded first
    local_only = talk or intent.action in LOCAL_ONLY or intent.action == "yes" or (
        intent.action == "custom" and "run" in a.commands[intent.target])
    a.ai_tried = not a.from_ai and a.cfg.get("ai", {}).get("mode") == "always" and not local_only
    return a.ai_tried and ask(a, text, offline_ok=True)


def unknown(a, text: str, intent: Intent) -> bool:
    """Words no rule or skill claimed, and a "yes" with nothing to confirm: the AI's, if it asked or offered."""
    if intent.action == "yes":
        if not ((a.ai_question and time.time() - a.ai_question[2] < 30)                 # "Want me to open News?"
                or (a.last_answer and time.time() - a.last_answer[2] < 30
                    and OFFER.search(a.last_answer[1]))):                               # "…if you'd like." "yes please"
            return False
    elif a.ai_tried:                           # AI mode "always" already had its go
        return False
    ask(a, text)
    return True


def handle(a, intent: Intent) -> None:
    """"ask <question>" ("talk" is taken by first())."""
    if a.ai_tried or not intent.target:        # the AI already had its go
        a.say(a.cfg["assistant"]["not_understood"] if intent.target else "What's your question?")
    else:
        ask(a, intent.target)


def status(a) -> dict:
    return {"ai": a.cfg.get("ai", {}).get("providers", [])}


def health(a) -> list:
    from ...health import item
    return [item(f"AI: {p}", ok, ("running" if p == "ollama" else "key saved") if ok else
                 ("not running" if p == "ollama" else "no key"),
                 "Install and start it from ollama.com." if p == "ollama" else "Add a key under Settings, AI.")
            for p in a.cfg.get("ai", {}).get("providers", []) for ok in [ai.ready(p)]]


# ── one-off questions ──
def command_ok(a, command: str) -> bool:
    """Only commands you could say yourself, and never goodnight or your `run` commands."""
    from ...main import FEATURE as FEATURES, LOCAL_ONLY
    from ... import skills
    intent = parse_command(command, a.phrases)
    if intent.action in (*LOCAL_ONLY, "unknown", "ask", "talk", "hello") or not a.on(FEATURES.get(intent.action)):
        return False
    if intent.action == "custom":
        return "run" not in a.commands[intent.target]
    if intent.action in ("open", "close"):
        return not intent.fallback and a.apps.resolve(intent.target) is not None
    if (skill := skills.BY_ACTION.get(intent.action)) and skill.ai_ok:
        return skill.ai_ok(command, a)
    return True


def answer_size(a) -> tuple[str, int, int]:
    """[ai] answer_length: what the AI is told, and the token caps for a question and a conversation turn."""
    return ANSWER_LENGTH.get(a.cfg.get("ai", {}).get("answer_length", "normal"), ANSWER_LENGTH["normal"])


def ai_prompt(a, text: str = "") -> str:
    """The full prompt for a one-off AI request. To save tokens, only the apps and menu items
    that look like what was said go along (not all 100 apps and 300 menu items)."""
    from ...main import relevant
    custom = [n for n, c in a.commands.items() if "run" not in c]
    name = a.cfg["assistant"]["name"]
    return (f"You are {name}, a voice assistant on a Mac. The user's words come from speech recognition "
            "and may be misheard; guess what they meant. Reply with JSON only: "
            '{"command": "...", "answer": "..."}.\n'
            "If they want something done that is in the command list, put it in \"command\" exactly as "
            "written there (fill in <app>, <time>, <message>) and leave \"answer\" empty. Otherwise leave "
            f"\"command\" empty and put a reply in \"answer\": {answer_size(a)[0]}, written to be "
            "spoken aloud (no lists, markdown or emoji). If you don't know, say so briefly. "
            "Only if you really can't tell what they want, ask one short question back, ending "
            "with a question mark (the user can answer it). If the words are garbled or clearly not meant for you (background talk, TV), "
            "leave both empty.\n\n"
            f"Commands: {ai_commands(a)}, {', '.join(f'{c} mode' for c in custom)}, open <app>, close <app>.\n"
            f"Apps: {', '.join(relevant(text, a.apps.apps, 12))}." + personal(a, text))


def ai_commands(a) -> str:
    """One way to say each command, for the AI (every variant would cost tokens for nothing): the
    skills' that are on. Never goodnight: the AI may not run it."""
    return ", ".join(s.AI for s in a.skills_on("AI"))


def personal(a, text: str | None = "") -> str:
    """What the AI should know about you and what just happened, so "close it" and "what
    should I cook" fit: what the skills that are on add (shortcuts, the app in front, memory,
    news), and the last app."""
    out = "".join(s.prompt(a, text) for s in a.skills_on("prompt"))
    if a.last_app:
        out += f"\nThe last app the user opened or closed: {a.last_app} (\"it\" may mean that)."
    return out


def asked_ai(a) -> None:
    """The panel shows the last thing heard as "Asked AI"."""
    if a.recent and "heard" in a.recent[-1]:
        a.recent[-1]["action"] = "ai"


def ask(a, text: str, offline_ok: bool = False) -> bool:
    """The AI answers or picks a command. With `offline_ok`, returns False (and says nothing)
    when no AI could be reached or it made nothing of it, so the caller handles it locally."""
    if a.recent and "heard" in a.recent[-1]:
        asked_ai(a)
        a.save_state(recent=list(a.recent))
    asked = text
    if a.ai_question and time.time() - a.ai_question[2] < 60:   # the answer to its question
        asked = f'(Earlier the user said "{a.ai_question[0]}" and you asked "{a.ai_question[1]}".) {text}'
    elif a.last_answer and time.time() - a.last_answer[2] < 60:   # a follow-up question
        asked = f'(Earlier the user said "{a.last_answer[0]}" and you answered "{a.last_answer[1]}".) {text}'
    a.ai_question = a.last_answer = None
    reply, spoken = ask_spoken(a, ai_prompt(a, asked), asked, answer_size(a)[1])
    if reply is None and spoken:
        return True
    if reply is None:
        if offline_ok:
            return False
        a.say("Sorry, I couldn't reach the AI.")
        return True
    print(f"  AI: {reply}")
    if reply["command"] and command_ok(a, reply["command"]):
        a.handle_unlocked(reply["command"])
    elif reply["answer"]:
        if not spoken:
            a.say(reply["answer"])
        if reply["answer"].rstrip().endswith("?"):    # it asked something: voice listens for the answer
            a.ai_question = (text, reply["answer"], time.time())
        else:                                         # you may ask on about it, no wake word
            a.last_answer = (text, reply["answer"], time.time())
    elif offline_ok:
        return False
    elif reply["command"]:       # a command it may not run (goodnight) or that doesn't exist
        a.say(a.cfg["assistant"]["not_understood"])
    else:                        # the AI thinks it wasn't meant for us (talk in the room, a call): stay quiet
        print("  (AI: not meant for me, staying quiet)")
    return True


def ask_spoken(a, system: str, text, max_tokens: int = 300) -> tuple[dict | None, bool]:
    """ai.ask, speaking the answer sentence by sentence while the AI is still writing it.
    Returns (reply, spoken): spoken = the answer has been said already."""
    feed, out = ai.AnswerFeed(), {}

    def work():
        try:
            out["reply"] = ai.ask(a.cfg.get("ai", {}), system, text, max_tokens=max_tokens,
                                  on_usage=lambda p, used_in, used_out: a.count("ai", p, (used_in, used_out)),
                                  on_answer=feed.update)
        finally:
            feed.close()
    a.lap("ai")
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    wait = threading.Timer(3.0, a.say, ["One moment."])   # only if the answer takes a while
    wait.start()
    feed.started.wait()
    wait.cancel()
    if feed.streamed():
        a.lap("ai_first")
        a.say(feed.sentences())
    worker.join()
    a.lap("ai_done")
    return out.get("reply"), feed.streamed()


# ── conversation ("let's talk") ──
def talking(a) -> bool:
    if a.talk and time.time() - a.talk["last"] > TALK_IDLE:
        a.talk = None                          # idle too long: forget it
    return a.talk is not None


def converse(a, text: str, intent: Intent) -> bool:
    """Starts, ends or continues the conversation. False: a real command ("pause the music"),
    handled as usual without the AI; the conversation goes on after it."""
    if intent.action == "talk":
        a.talk = {"history": [], "summary": "", "last": time.time()}
        a.say("Sure. What's on your mind?")
        return True
    if intent.action == "cancel" or normalize(text) in TALK_END:
        a.talk = None
        a.say("Okay, talk later.")
        return True
    a.talk["last"] = time.time()
    if intent.action not in ("unknown", "ask", "hello") and not intent.fallback:
        return False
    turn(a, intent.target if intent.action == "ask" and intent.target else text)
    return True


def talk_prompt(a) -> str:
    """Short on purpose: no command list. If the AI wants to act, turn() asks again with it."""
    name = a.cfg["assistant"]["name"]
    prompt = (f"You are {name}, a voice assistant on a Mac, in a spoken conversation. The user's words come "
              "from speech recognition and may be misheard; guess what they meant. Reply with JSON only: "
              '{"command": "", "answer": "..."}. "answer": ' + answer_size(a)[0] + ", written to be spoken "
              "aloud (no lists, markdown or emoji). If they want something done on the Mac (an app, music, "
              'a reminder, a menu item), put it in "command" in a few plain words, like "pause the music", '
              'and leave "answer" empty. If the words are garbled or not meant for you, leave both empty.')
    if a.talk and a.talk["summary"]:
        prompt += f" Earlier they asked: {a.talk['summary']}."
    return prompt + personal(a, None)          # None: a conversation (no app context, to save tokens)


def trim_talk(a) -> None:
    """Keep the last few messages word for word; older questions become a one-line summary
    (no extra AI call). The history always starts with the user, as Claude requires."""
    t = a.talk
    h = t["history"]
    while len(h) > 1 and (len(h) > TALK_KEEP or sum(len(m["content"]) for m in h) > TALK_CHARS
                          or h[0]["role"] != "user"):
        old = h.pop(0)
        if old["role"] == "user":
            t["summary"] = f"{t['summary']}; {old['content']}".strip("; ")[-TALK_SUMMARY:]


def turn(a, text: str) -> None:
    """One conversation turn: the short prompt plus the small history."""
    asked_ai(a)
    t = a.talk
    t["history"].append({"role": "user", "content": text})
    trim_talk(a)
    reply, spoken = ask_spoken(a, talk_prompt(a), t["history"], answer_size(a)[2])
    t["last"] = time.time()
    if reply is None:
        a.talk = None
        a.say("Sorry, I couldn't reach the AI, so I can't talk right now.")
        return
    print(f"  AI (talk, {len(talk_prompt(a)) + sum(len(m['content']) for m in t['history'])} chars sent): {reply}")
    if reply["command"] and command_ok(a, reply["command"]):
        t["history"].append({"role": "assistant", "content": f"(did: {reply['command']})"})
        a.handle_unlocked(reply["command"])
    elif reply["command"]:                     # wants to act, but not in words Mini knows:
        t["history"].pop()                     # ask once more with the full command list
        ask(a, text)
    elif reply["answer"]:
        t["history"].append({"role": "assistant", "content": reply["answer"]})
        if not spoken:
            a.say(reply["answer"])
    else:
        t["history"].pop()
        a.say(a.cfg["assistant"]["not_understood"])
