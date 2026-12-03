"""Small Swift helpers (ui/*.swift) for what Python can't do well on a Mac: Apple Maps, app menus.

Each is compiled the first time it's needed (and again when its source changes) into bin/.
They print one line of JSON; {"error": "..."} means it couldn't, with a reason you can say.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from .paths import DATA, ROOT


def build(name: str) -> Path:
    """Compiles ui/<Name>.swift into bin/mini-<name> if it's missing or older than its source."""
    source = ROOT / "ui" / f"{name.capitalize()}.swift"
    binary = DATA / "bin" / f"mini-{name}"
    if stale(binary, source):
        binary.parent.mkdir(exist_ok=True)
        print(f"  (building the {name} helper, once…)")
        built = subprocess.run(["xcrun", "swiftc", "-O", "-o", str(binary), str(source)], capture_output=True, text=True)
        if built.returncode != 0:
            raise RuntimeError(f"the {name} helper couldn't be built (needs: xcode-select --install)")
        built_from(binary, source)
    return binary


def stale(binary: Path, source: Path) -> bool:
    """Missing, or built from other source. By content, not date: an upgrade gives every file a
    new date, and a rebuild costs seconds (and a new signature, which macOS may ask about again)."""
    stamp = binary.with_name(binary.name + ".source")
    return not binary.exists() or not stamp.exists() or stamp.read_text() != hashlib.sha256(source.read_bytes()).hexdigest()


def built_from(binary: Path, source: Path) -> None:
    binary.with_name(binary.name + ".source").write_text(hashlib.sha256(source.read_bytes()).hexdigest())


def run(name: str, *args: str, timeout: float = 20):
    """Runs ui/<Name>.swift as bin/mini-<name>; raises RuntimeError with a sayable reason."""
    binary = build(name)
    out = subprocess.run([str(binary), *args], capture_output=True, text=True, timeout=timeout)
    try:
        reply = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError(f"the {name} helper didn't answer") from None
    if isinstance(reply, dict) and reply.get("error"):
        raise RuntimeError(reply["error"])
    return reply


TRANSCRIBE_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>com.mini-assistant.transcribe</string>
  <key>CFBundleExecutable</key><string>MiniTranscribe</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
  <key>NSSpeechRecognitionUsageDescription</key><string>Mini turns your questions into text, on this Mac only.</string>
</dict></plist>"""


def transcribe(audio: list[bytes], rate: int = 16000) -> str:
    """Speech to text with Apple's on-device recognizer (ui/Transcribe.swift). It must run as an
    app (macOS asks for Speech Recognition permission per app), so it's built into bin/ as one and
    started with `open`. Raises RuntimeError with a sayable reason."""
    import tempfile
    import wave
    app = DATA / "bin" / "MiniTranscribe.app"
    exe, source = app / "Contents/MacOS/MiniTranscribe", ROOT / "ui" / "Transcribe.swift"
    if stale(app, source) or not exe.exists():   # the stamp sits beside the app: inside, it breaks the signature
        print("  (building the transcribe helper, once…)")
        exe.parent.mkdir(parents=True, exist_ok=True)
        (app / "Contents/Info.plist").write_text(TRANSCRIBE_PLIST)
        if subprocess.run(["xcrun", "swiftc", "-O", "-o", str(exe), str(source)], capture_output=True).returncode:
            raise RuntimeError("the transcribe helper couldn't be built (needs: xcode-select --install)")
        subprocess.run(["codesign", "--force", "--sign", "-", str(app)], capture_output=True)   # ad hoc: needed on Apple Silicon
        built_from(app, source)
    with tempfile.TemporaryDirectory() as d:
        wav, out = Path(d) / "heard.wav", Path(d) / "out.json"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            # Apple returns nothing when the recording ends in a long pause: cut the quiet tail.
            import numpy as np
            samples = np.frombuffer(b"".join(audio), dtype=np.int16)
            loud = np.flatnonzero(np.abs(samples) > 1000)
            w.writeframes(samples[:loud[-1] + rate // 2].tobytes() if len(loud) else samples.tobytes())
        subprocess.run(["open", "-W", "-n", "--stdout", str(out), str(app), "--args", str(wav)], timeout=30)
        try:
            reply = json.loads(out.read_text())
        except (OSError, ValueError):
            raise RuntimeError("the transcribe helper didn't answer") from None
    if reply.get("error"):
        raise RuntimeError(reply["error"])
    return reply["text"]


_core_audio = None


def bluetooth_output() -> bool:
    """Does sound go to Bluetooth headphones/speakers right now? (CoreAudio, ~0.1 ms after the first call)"""
    import ctypes
    global _core_audio

    class Address(ctypes.Structure):
        _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]

    def get(obj: int, selector: bytes) -> int:
        addr, out, size = Address(int.from_bytes(selector, "big"), int.from_bytes(b"glob", "big"), 0), ctypes.c_uint32(), ctypes.c_uint32(4)
        if _core_audio.AudioObjectGetPropertyData(obj, ctypes.byref(addr), 0, None, ctypes.byref(size), ctypes.byref(out)):
            raise OSError("CoreAudio")
        return out.value
    try:
        _core_audio = _core_audio or ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        transport = get(get(1, b"dOut"), b"tran")          # the system's default output device, then how it's connected
    except OSError:                                        # not a Mac, or no output device
        return False
    return transport.to_bytes(4, "big") in (b"blue", b"blea")


def lead_in() -> float:
    """Seconds of silence before the first word, on Bluetooth: headphones wake up on it, not on the speech."""
    return 0.3 if bluetooth_output() else 0
