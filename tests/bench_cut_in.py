"""Cutting in while Mini talks: how often Mini's own voice sets it off, and how often (and how
fast) "stop" / "hey mini" said over it is heard.

Mini's answers are made with your voice setting (Kokoro or Piper); the person cutting in is a
few macOS voices. Mixed digitally, so Mini's voice is louder and cleaner than its echo in a room:
a harsh test for false stops.     .venv/bin/python tests/bench_cut_in.py
"""
from __future__ import annotations

import json
import queue
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mini.paths import DATA  # noqa: E402
from mini.main import Assistant, load_config            # noqa: E402
from mini.voice import BLOCK, RATE, Voice                # noqa: E402

ANSWERS = [
    "The latest DeepSeek model is DeepSeek V4, released earlier this year.",
    "It's seventy-two degrees and sunny in Amsterdam right now.",
    "Traffic to work is light. About twenty-two minutes on the A10.",
    "Sure. What's on your mind?",
    "A prime lens has one focal length, so it's usually sharper and faster than a zoom.",
    "Okay, I'll remind you to call your mom at five.",
    "The Eiffel Tower is about three hundred and thirty metres tall.",
    "Stopping the music. Anything else?",
    "Step one is to open the project. Then export the timeline as a stop motion sequence.",
    "That's enough for today, the shop closes at six.",
    "Here's the top story: the markets went up a little this morning.",
    "Your next meeting is at two. It's a quick stand-up with the team.",
]
CUTS = ["stop", "hey mini", "hey mini stop", "be quiet"]
SPEAKERS = ["Samantha", "Daniel", "Karen"]


def load(path: str) -> np.ndarray:
    with wave.open(path) as w:
        rate, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    return np.interp(np.arange(0, len(x), rate / RATE), np.arange(len(x)), x) if rate != RATE else x


def say(text: str, voice: str) -> np.ndarray:
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["say", "-v", voice, "-o", f.name, "--data-format=LEI16@16000", text], check=True)
        return load(f.name)


def run(v: Voice, audio: np.ndarray) -> tuple[str, float]:
    """What the cut-in recognizer catches in `audio`, and when (seconds), the way main.py feeds it."""
    rec = v.new_cut_in()
    pcm = np.clip(audio, -32768, 32767).astype(np.int16).tobytes()
    step = BLOCK * 2
    for i in range(0, len(pcm), step):
        if rec.AcceptWaveform(pcm[i:i + step]) and (hit := v.cut_in(json.loads(rec.Result()))):
            return hit, (i + step) / 2 / RATE
    return v.cut_in(json.loads(rec.FinalResult())), len(pcm) / 2 / RATE


def main() -> None:
    a = Assistant(load_config())
    cfg = a.cfg
    v = Voice(DATA / cfg["listen"]["model_path"], a.wake_phrase, 8, queue.Queue(), [], {}, use_grammar=False)
    v.min_conf = cfg.get("wake", {}).get("min_confidence", 0.9)
    print(f"voice: {a.voice_name()}")
    mini = []
    for text in ANSWERS:
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            a.mac.kokoro.wav(text, f.name) if a.mac.kokoro else a.mac._piper_wav(text, f.name)
            mini.append(load(f.name))
    false = [(t, hit) for t, m in zip(ANSWERS, mini) if (hit := run(v, m)[0])]
    print(f"Mini's own voice taken as a cut-in: {len(false)}/{len(mini)}")
    for t, hit in false:
        print(f"   {hit!r} in {t!r}")
    for level in (1.0, 0.5):
        heard, waits = 0, []
        total = 0
        for i, m in enumerate(mini):
            for j, cut in enumerate(CUTS):
                you = say(cut, SPEAKERS[(i + j) % len(SPEAKERS)])
                at = int(len(m) * 0.4)
                mix = np.concatenate([m, np.zeros(RATE)])
                mix[at:at + len(you)] += you * level
                hit, t = run(v, mix)
                total += 1
                want = "stop" if "stop" in cut or cut == "be quiet" else a.wake_phrase
                if hit in ("stop", a.wake_phrase):
                    heard += 1
                    waits.append(t - (at + len(you)) / RATE)
        print(f"cut-ins heard over Mini's voice (you at {level:.0%} of its loudness): {heard}/{total}, "
              f"median {np.median(waits) if waits else 0:.2f} s after you finished")
    if a.mac.kokoro and a.mac.kokoro._worker:
        a.mac.kokoro._worker.kill()


if __name__ == "__main__":
    main()
