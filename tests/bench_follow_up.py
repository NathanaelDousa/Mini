"""Follow-ups by voice: Mini's real follow-up loop (handle_and_follow_up -> hear -> the recognizers)
fed with macOS `say` recordings, the AI faked (no network, no tokens). An answer, a follow-up
question, "yes" to an offer, and a stray "yes" after a plain answer.   ./.venv/bin/python tests/bench_follow_up.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import bench_speech as B
from mini import ai
b = B.Bench("always"); a = b.a
del a.handle                                   # the real handle() again
a.cfg["listen"]["more_seconds"] = 5
spoken, sent, ran = [], [], []
a.say = lambda text: spoken.append(text if isinstance(text, str) else " ".join(text))
a.handle_unlocked = lambda text: ran.append(text)
real_hear = a.hear
def hear(audio, seconds=0, commands_only=False):   # each listening turn: the next recording, after the queue clear
    if not audio and turns:
        for blk in B.blocks(np.concatenate([B.silence(0.4), turns.pop(0), B.silence(2.0)])):
            a.q.put(bytes(blk))
    return real_hear(audio, seconds, commands_only)
a.hear = hear
def flow(first, said, replies, voice):
    global turns
    turns = [B.speech(s, voice) for s in said]
    spoken.clear(); sent.clear(); ran.clear()
    it = iter(replies)
    ai.ask = lambda c, s, t, **kw: sent.append(t) or next(it)
    a.last_answer = a.ai_question = None
    a.handle_and_follow_up(first)
    return list(sent), list(ran)
A = lambda s: {"command": "", "answer": s}
CASES = [
  ("answer, follow-up, yes to offer", "what's the latest news", ["and what about sports", "yes please"],
   [A("Markets rose a little this morning."), A("Your team won. I can open the News app if you'd like."),
    {"command": "open News", "answer": ""}], lambda sent, ran: len(sent) == 3 and "sports" in sent[1] and "News app" in sent[2] and ran == ["open News"]),
  ("offer as a question, 'yeah'", "what's the latest news", ["yeah"],
   [A("Want me to open the News app?"), {"command": "open News", "answer": ""}],
   lambda sent, ran: len(sent) == 2 and ran == ["open News"]),
  ("offer as a question, 'sure'", "what's the latest news", ["sure"],
   [A("Want me to open the News app?"), {"command": "open News", "answer": ""}],
   lambda sent, ran: len(sent) == 2 and ran == ["open News"]),
  ("plain answer, stray 'yes'", "how tall is the eiffel tower", ["yes"],
   [A("About 330 metres.")], lambda sent, ran: len(sent) == 1),
]
for voice in B.VOICES:
    for name, first, said, replies, ok in CASES:
        sent_, ran_ = flow(first, said, replies, voice)
        print(f"{'✓' if ok(sent_, ran_) else '✗'} {voice:8} {name:32} AI got {[s[-40:] for s in sent_]} ran {ran_}")
