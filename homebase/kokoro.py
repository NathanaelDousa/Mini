"""The realistic voice: Kokoro (82M parameters, Apache-2.0), offline. Heavier than Piper:
~300 MB of RAM while loaded and about 0.7 s of work per second of speech on an M1.

To feel quick it streams (the next sentence is made while this one plays) and stays loaded
for `keep_seconds` after it last spoke, in its own process, which then quits (all memory back).
Installed with ./install.sh --kokoro (models/kokoro/).
"""
from __future__ import annotations

import json
import queue
import re
import select
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

# A few of its English voices (the best-rated first). a = American, b = British; f/m = female/male.
VOICES = {"af_heart": "Heart (American, female)", "af_bella": "Bella (American, female)",
          "af_nicole": "Nicole (American, female, soft)", "am_michael": "Michael (American, male)",
          "am_fenrir": "Fenrir (American, male, deep)", "bf_emma": "Emma (British, female)",
          "bm_george": "George (British, male)", "bm_fable": "Fable (British, male)"}
MODEL, VOICE_FILE = "kokoro-v1.0.int8.onnx", "voices-v1.0.bin"


def installed(folder: Path) -> bool:
    if not ((folder / MODEL).exists() and (folder / VOICE_FILE).exists()):
        return False
    import importlib.util
    return importlib.util.find_spec("kokoro_onnx") is not None    # without importing it (RAM)


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


class KokoroVoice:
    """Talks to a separate worker process (python -m homebase.kokoro) that holds the model.
    The worker quits `keep_seconds` after its last sentence, and macOS gets all of its memory
    back: inside HOMEBASE's own process the ~300 MB would stay claimed (measured)."""

    def __init__(self, folder: Path, voice: str = "af_heart", speed: float = 1.0, keep_seconds: float = 120):
        self.folder, self.voice, self.speed, self.keep = folder, voice, speed, keep_seconds
        self.lang = "en-gb" if voice.startswith("b") else "en-us"
        self._worker: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def warm(self) -> None:
        """Start the worker now (it loads the model while you're still talking), without waiting."""
        with self._lock:
            self._start()

    def _start(self) -> None:
        if self._worker is None or self._worker.poll() is not None:
            self._worker = subprocess.Popen(
                [sys.executable, "-m", "homebase.kokoro", str(self.folder), str(self.keep)],
                cwd=Path(__file__).resolve().parent.parent, text=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def _make(self, text: str, path: str | Path) -> None:
        """One request to the worker (started if it isn't running): `text` into a .wav at `path`."""
        with self._lock:
            self._start()
            req = {"text": text, "path": str(path), "voice": self.voice, "speed": self.speed, "lang": self.lang}
            try:
                self._worker.stdin.write(json.dumps(req) + "\n")
                self._worker.stdin.flush()
                reply = json.loads(self._worker.stdout.readline() or '{"error": "the voice worker stopped"}')
            except (BrokenPipeError, ValueError):     # it quit right as we asked: next call starts a new one
                reply = {"error": "the voice worker stopped"}
        if reply.get("error"):
            raise RuntimeError(reply["error"])

    def wav(self, text: str, path: str | Path) -> None:
        """All of `text` into one .wav file."""
        self._make(text, path)

    def speak(self, text: str) -> None:
        """Plays sentence by sentence; the next one is made while the current one plays."""
        ready: queue.Queue = queue.Queue(maxsize=2)

        def make():
            try:
                for s in sentences(text):
                    name = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
                    self._make(s, name)
                    ready.put(name)
            except Exception as e:
                ready.put(e)
            finally:
                ready.put(None)

        threading.Thread(target=make, daemon=True).start()
        played = False
        while (item := ready.get()) is not None:
            if isinstance(item, Exception):
                if not played:
                    raise item                     # nothing said yet: Mac.say falls back to Piper
                break
            subprocess.run(["afplay", item], check=False)
            Path(item).unlink(missing_ok=True)
            played = True


def worker(folder: Path, keep: float) -> None:
    """The worker: loads the model once, makes .wav files on request, quits when idle."""
    import onnxruntime as ort
    from kokoro_onnx import Kokoro
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4                  # fastest on an M1 (measured: 8 is slower)
    session = ort.InferenceSession(str(folder / MODEL), options, providers=["CPUExecutionProvider"])
    model = Kokoro.from_session(session, str(folder / VOICE_FILE))
    model.create("Hi.", voice="af_heart", lang="en-us")   # the first one is slow (~2 s of set-up): do it now
    while select.select([sys.stdin], [], [], keep)[0]:
        line = sys.stdin.readline()
        if not line:
            return                                    # HOMEBASE quit
        try:
            r = json.loads(line)
            parts = [model.create(s, voice=r["voice"], speed=r["speed"], lang=r["lang"]) for s in sentences(r["text"])]
            _write(r["path"], np.concatenate([p[0] for p in parts]), parts[0][1])
            print(json.dumps({"ok": True}), flush=True)
        except Exception as e:
            print(json.dumps({"error": str(e)}), flush=True)


def _write(path, samples: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    worker(Path(sys.argv[1]), float(sys.argv[2]))
