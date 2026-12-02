"""Speech bench: how well does Mini understand what was said? Not a pass/fail test, a measurement.

macOS `say` speaks ~60 sentences in several voices; Mini's real listening code (wake word ->
voice_command -> hear) runs on them as fast as it can (no real-time fake mic). For each it
records what the command grammar heard, what free listening heard and what reached handle().

  ./.venv/bin/python tests/bench_speech.py              (all voices; ~3 minutes)
  ./.venv/bin/python tests/bench_speech.py --quick      (one voice)
  ./.venv/bin/python tests/bench_speech.py --show       (every sentence, not only the misses)

Scores:
  commands   the right command ran (action + target)
  questions  never forced into a command; how close the text the AI would get is (word accuracy)
  talk       background/call talk: nothing happened
"""
import argparse
import hashlib
import json
import queue
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mini.main import ROOT, Assistant, load_config
from mini.commands import normalize, parse
from mini.voice import BLOCK, Voice
from mini import menus

Assistant.save_state = lambda self, **changes: self.state.update(changes)   # never touch state.json
menus.front_menus = lambda max_age=5, ask=False: ("Finder", [["File", "New Folder"]])

VOICES = ["Samantha", "Daniel", "Karen", "Moira"]
COMMANDS = [   # (said, what it should run: same intent as this text)
    "what time is it", "open photoshop", "close spotify", "volume up", "mute", "what's the weather",
    "will it rain tomorrow", "next song", "pause the music", "what's playing", "how much space is left",
    "lock the screen", "go to sleep", "remind me in ten minutes to check the export",
    "set a timer for five minutes", "what are my reminders", "how long to get home",
    "where is the nearest supermarket", "work mode", "let's go into chill mode",
]
NEAR = [       # near-misses: not in the grammar word for word  (said, same intent as)
    ("turn the volume up", "volume up"), ("skip this track", "next song"),
    ("how's the weather looking", "what's the weather"), ("what song is playing right now", "what's playing"),
    ("is it going to rain tomorrow", "will it rain tomorrow"), ("make it louder", "volume up"),
    ("what's the time right now", "what time is it"), ("turn the music off", "pause the music"),
]
QUESTIONS = [
    "what's the latest deepseek model", "what AI model are you", "how tall is the eiffel tower",
    "who won the world cup in twenty twenty two", "how many frames are in three seconds at twenty four fps",
    "what's the capital of australia", "how do I export a gif in photoshop", "what is the speed of light",
    "explain what a codec is", "how far away is the moon", "what should I eat for dinner tonight",
    "tell me a joke", "what's the difference between rain and snow", "who wrote romeo and juliet",
    "how do I make a good cup of coffee", "what year did the first iphone come out",
    "what's the best way to color grade footage", "how many days until christmas",
    "what is a good name for a cat", "why is the sky blue",
]
TALK = [       # no "hey mini" meant: background talk and calls
    "hey, many people came to the party", "hey Minnie, how are you doing", "hey, me neither, I didn't see it",
    "honey, what time is it", "I think the weather is nice today", "can you open the window please",
    "the money is on the table", "my knee hurts a bit today", "let's talk about the budget tomorrow",
    "hi many, nice to see you", "we should close the deal this week", "what time is the meeting",
]
TMP = Path(tempfile.gettempdir()) / "mini-bench"     # spoken sentences, kept between runs
TMP.mkdir(exist_ok=True)


def speech(text: str, voice: str) -> np.ndarray:
    p = TMP / f"{hashlib.md5(f'{voice}|{text}'.encode()).hexdigest()}.wav"
    if not p.exists():                         # written aside, then moved: never half a file in the cache
        part = p.with_suffix(".part.wav")
        subprocess.run(["say", "-v", voice, "-o", str(part), "--data-format=LEI16@16000", text], check=True, timeout=60)
        part.replace(p)
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def silence(seconds: float) -> np.ndarray:
    return np.random.default_rng(0).normal(0, 60, int(16000 * seconds)).astype(np.int16)


def blocks(audio: np.ndarray) -> list[np.ndarray]:
    return [audio[i:i + BLOCK].reshape(-1, 1) for i in range(0, len(audio) - BLOCK, BLOCK)]


class Clock:
    """Fake time for mini.voice and mini.main: waiting on an empty queue costs nothing, because
    in the bench nothing more will come (the real code waits for the mic until its deadline)."""
    now = 1e9

    def time(self):
        return self.now


class FastQueue(queue.Queue):
    def get(self, block=True, timeout=None):
        try:
            return super().get(block=False)
        except queue.Empty:
            CLOCK.now += timeout or 0.5
            raise


CLOCK = Clock()
import mini.main, mini.voice
mini.main.time = mini.voice.time = type("T", (), {"time": staticmethod(CLOCK.time), "sleep": staticmethod(time.sleep)})


class Bench:
    def __init__(self, ai_mode: str, apple: bool = False):
        cfg = load_config()
        cfg["features"].update(http=False, ai=True)
        cfg["ai"]["mode"] = ai_mode
        cfg["listen"].update(more_seconds=0, max_seconds=4)
        a = self.a = Assistant(cfg, dry_run=True)
        a.q = FastQueue()
        listen = cfg["listen"]
        a.voice = Voice(ROOT / listen["model_path"], a.wake_phrase, listen["max_seconds"], a.q,
                        a.apps.spoken_names(), a.phrases, True, True, [p for s in a.skills_on("PHRASES") for p in s.PHRASES])
        a.voice.min_conf = cfg["wake"].get("min_confidence", 0.9)
        a.voice.apple = apple
        a.mac.say_quick = lambda text: None
        a.say = lambda text: None
        self.handled, self.later = [], []
        a.handle = self.handled.append
        real_hear = a.hear

        def hear(audio, seconds=0, commands_only=False):   # "hey mini" … "Yes?" … then the command
            if not audio and self.later:
                for b in self.later:
                    a.q.put(b)
                self.later = []
            return real_hear(audio, seconds, commands_only)
        a.hear = hear
        v, self.log = a.voice, {}
        real_listen, real_free = v.listen, v.finish_sentence

        def listen(*args, **kw):
            out = real_listen(*args, **kw)
            self.log.setdefault("grammar", out[0])
            return out

        def free(audio, **kw):
            out = real_free(audio, **kw)
            self.log.setdefault("free", out)
            return out
        v.listen, v.finish_sentence = listen, free

    def run(self, audio: np.ndarray, then: np.ndarray | None = None) -> str:
        """The wake stage of Assistant.run(), then voice_command(). What handle() got ("" = nothing)."""
        a = self.a
        self.handled.clear()
        self.log = {}
        a.talk = a.ai_question = a.pending_confirm = a.menu_choice = None
        with a.q.mutex:
            a.q.queue.clear()
        self.later = blocks(np.concatenate([then, silence(2.0)])) if then is not None else []
        rec, utterance, fed = a.voice.new_wake(), [], 0
        bs = blocks(np.concatenate([silence(0.3), audio, silence(2.0)]))
        for n, b in enumerate(bs):
            utterance.append(bytes(b))
            fed += 1
            if not rec.AcceptWaveform(utterance[-1]):
                continue
            result = json.loads(rec.Result())
            heard, utterance = utterance, []
            start = a.voice.wake_start(result)
            if start is None:
                continue
            heard = heard[max(0, int(start * 16000 / BLOCK) - (fed - len(heard)) - 3):]
            for rest in bs[n + 1:]:
                a.q.put(rest)
            a.voice_command(heard, a.voice.said_more(result))
            break
        return " | ".join(self.handled)


def words_right(said: str, heard: str) -> float:
    """1 - word error rate (0..1)."""
    s, h = normalize(said).split(), normalize(heard).split()
    return max(0.0, 1 - Levenshtein.distance(s, h) / max(1, len(s)))


def same_command(want: str, got: str, phrases) -> bool:
    if not got or " | " in got:
        return False
    w, g = parse(want, phrases), parse(got, phrases)
    if w.action != g.action:
        return False
    if w.action in ("remind", "near", "ask", "project"):        # free words: close is good enough
        return fuzz.ratio(w.target, g.target) >= 80
    return w.target == g.target


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="one voice")
    ap.add_argument("--show", action="store_true", help="every sentence, not just misses")
    ap.add_argument("--mode", default="always", choices=("always", "fallback"), help="[ai] mode")
    ap.add_argument("--json", metavar="FILE", help="save every result")
    ap.add_argument("--apple", action="store_true", help='free speech by Apple ([listen] free_speech = "apple")')
    args = ap.parse_args()
    voices = VOICES[:1] if args.quick else VOICES
    b = Bench(args.mode, args.apple)
    ph = b.a.phrases
    wake = b.a.wake_phrase
    rows, t0 = [], time.time()
    for voice in voices:
        for kind, said, want, how in (
                [("command", s, s, "breath") for s in COMMANDS] + [("command", s, s, "pause") for s in COMMANDS]
                + [("near", s, w, "breath") for s, w in NEAR] + [("near", s, w, "pause") for s, w in NEAR]
                + [("question", s, s, "breath") for s in QUESTIONS] + [("question", s, s, "pause") for s in QUESTIONS]
                + [("talk", s, "", "-") for s in TALK]):
            if how == "breath":
                got = b.run(speech(f"{wake}, {said}", voice))
            elif how == "pause":
                got = b.run(np.concatenate([speech(wake, voice), silence(0.8)]), speech(said, voice))
            else:
                got = b.run(speech(said, voice))
            if kind in ("command", "near"):
                ok = same_command(want, got, ph)
            elif kind == "question":
                g = parse(got, ph)
                ok = not got or g.fallback or g.action == "ask"        # never forced into a command
            else:
                ok = not got
            rows.append({"voice": voice, "kind": kind, "how": how, "said": said, "got": got, "ok": ok,
                         "grammar": b.log.get("grammar", ""), "free": b.log.get("free", ""),
                         "words": words_right(said, got) if kind == "question" and got else None})
            r = rows[-1]
            if args.show or not ok:
                print(f"{'✓' if ok else '✗'} {voice:8} {kind:8} {how:6} {said!r:50} -> {got!r}"
                      f"   [grammar {r['grammar']!r}, free {r['free']!r}]")
    print(f"\n{len(rows)} runs in {time.time() - t0:.0f} s, voices: {', '.join(voices)}, AI mode {args.mode}\n")
    for kind, how in [("command", "breath"), ("command", "pause"), ("near", "breath"), ("near", "pause"),
                      ("question", "breath"), ("question", "pause"), ("talk", "-")]:
        rs = [r for r in rows if r["kind"] == kind and r["how"] == how]
        line = f"{kind:8} {how:6} {sum(r['ok'] for r in rs):3}/{len(rs):3} ok"
        if kind == "question":
            sent = [r for r in rs if r["got"]]
            line += (f"   reached the AI {len(sent):3}/{len(rs)}"
                     f"   word accuracy {np.mean([r['words'] for r in sent]) if sent else 0:.0%}")
        print(line)
    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
