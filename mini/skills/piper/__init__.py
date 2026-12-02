"""The light voice: Piper, offline. Loaded per sentence (~0.5 s) and released after, so it holds
no RAM between commands. A voice module (see mini/skills/__init__.py); also Kokoro's backup."""
from __future__ import annotations

import importlib.util
import tempfile
import wave
from pathlib import Path

from ...helpers import lead_in
from ...paths import DATA

FEATURE = "piper"


def installed() -> bool:
    # find_spec checks Piper is installed without importing it: an import would load its
    # ONNX runtime into memory for good, and the point is to hold nothing between sentences.
    return any((DATA / "models/piper").glob("*.onnx")) and importlib.util.find_spec("piper") is not None


def voice(a, pick: str | None = None) -> PiperVoice | None:
    """[assistant] tts = "piper" or "auto", and the backup for "kokoro"."""
    c = a.cfg["assistant"]
    model = DATA / c.get("piper_voice", "models/piper/en_US-lessac-medium.onnx")
    if not model.exists() or (pick is None and c.get("tts", "auto") not in ("piper", "auto", "kokoro")):
        return None
    return PiperVoice(model, c.get("rate", 0))


class PiperVoice:
    label = "Piper"

    def __init__(self, model: Path, rate: int = 0):
        self.model, self.rate = model, rate

    def __repr__(self) -> str:                         # what a cached sound file was made with
        return f"Piper({self.model}, {self.rate})"

    def warm(self) -> None:
        pass                                           # nothing to load ahead: it loads per sentence

    def speak(self, parts, play, stop=None) -> None:
        for p in parts:
            with tempfile.NamedTemporaryFile(suffix=".wav") as f:
                self.wav(p, f.name)
                play(f.name)

    def wav(self, text: str, path) -> None:
        from piper import PiperVoice, SynthesisConfig
        voice = PiperVoice.load(str(self.model))
        speed = SynthesisConfig(length_scale=175 / self.rate if self.rate else 1.0)
        with wave.open(str(path), "wb") as w:
            voice.synthesize_wav(text, w, syn_config=speed)
        with wave.open(str(path)) as r:              # a lead-in Bluetooth headphones can wake up on
            params, frames = r.getparams(), r.readframes(r.getnframes())
        with wave.open(str(path), "wb") as w:
            w.setparams(params)
            w.writeframes(bytes(int(params.framerate * lead_in()) * params.sampwidth * params.nchannels) + frames)
