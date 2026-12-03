"""Speech recognition with Vosk: the model, the command grammar and the wake phrase.

This file decides *what was said*; main.py decides what to do with it.

Two recognizers do the work:
  - a tiny one that only knows the wake phrase, fed all day (about 1% of one CPU core)
  - a command one whose grammar is every sentence Mini understands (whole sentences are far
    more accurate than loose words), used only after the wake phrase or a "listen" clap.
Speech that isn't a known sentence (a question for the AI, a reminder message) is re-read by a
third, grammar-free recognizer.
"""
from __future__ import annotations

import json
import re
import queue
import subprocess
import time
from pathlib import Path

import numpy as np

from rapidfuzz import fuzz

from . import helpers
from .commands import OPEN_ENDED, grammar_phrases, parse, snap

RATE = 16000
BLOCK = 512          # 32 ms per block

# Sound-alikes the wake recognizer may pick instead of the wake phrase. With only "hey mini" and
# "unknown" to choose from, it forced "honey", "hi mini" and "hey man" into "hey mini" (33 false
# wakes out of 60 test sentences -> 13, with every real "hey mini" still heard). Too close a
# look-alike ("hey many", "minnie") would steal real wakes, so these are measured, not guessed.
LOOKALIKES = {"hey mini": ["hi mini", "honey", "money", "hey mommy", "hey man", "a mini", "my knee"]}


# Said while Mini talks, these stop it. Decoys: common words in Mini's answers that sound a bit
# like them, so its own voice coming back through the mic isn't read as "stop" (measured in
# tests/bench_cut_in.py).
CUT_IN = ["stop", "mini stop", "be quiet", "enough"]

# Turn-taking. A sentence ending in one of these isn't finished ("can you tell me about the",
# "um"): wait HOLD_UNFINISHED more seconds before taking it. In a conversation every pause gets
# HOLD_TALK (Vosk itself already waits ~1 s of silence). A known command is taken once it's been
# complete for EARLY_SECONDS, instead of Vosk's ~0.76 s (measured).
UNFINISHED = set("and but or so because um uh er like the a an to of with for if that my your is are was "
                 "about from in on at then when which who what how what's where where's who's how's why "
                 "can could would does tell".split())
HOLD_UNFINISHED, HOLD_TALK, EARLY_SECONDS = 1.5, 0.3, 0.35
UNKNOWN_QUIET = 0.8      # quiet after words the grammar doesn't know: on to free listening
QUIET_LEVEL = 400        # a block's peak below this (of 32767) is silence for EARLY_SECONDS
CUT_IN_DECOYS = ["top", "step", "shop", "stuff", "the", "it", "is", "a", "and", "of", "to", "in"]


def lookalikes(wake: str) -> list[str]:
    if wake in LOOKALIKES:
        return LOOKALIKES[wake]
    first, _, rest = wake.partition(" ")
    return [f"hi {rest}", f"a {rest}", "hey man"] if first == "hey" and rest else []


# A wake phrase heard less surely than min_conf, but this sure, twice within NEAR_MISS_SECONDS: it wakes.
NEAR_MISS, NEAR_MISS_SECONDS = 0.7, 6
SOUNDS_LIKE = 67              # see sounds_like()
WAKE_SETTLE_BLOCKS, WAKE_QUIET = 11, 0.15   # ~0.35 s quiet (under 15% of your voice) after "hey mini"


class Voice:
    near_miss = 0.0                   # when a wake phrase last scored between NEAR_MISS and min_conf
    # How sure the recognizer must be of each wake word (0-1). Real "hey mini" scores 1.0; look-alikes
    # in normal talk ("they mean", "hey, me neither") often score lower. Measured: 0.9 drops ~40% of
    # false wakes and no real ones. [wake] min_confidence changes it.
    min_conf = 0.9
    # How sure it must be of each word of a command. The grammar presses any speech into its own
    # words, but less surely: real commands score 1.0, questions forced into them 0.5-0.75.
    command_conf = 0.8
    apple = False      # [listen] free_speech = "apple": questions are read by Apple's on-device recognizer
    def __init__(self, model_path: Path, wake_phrase: str, max_seconds: float, q: queue.Queue,
                 app_names: list[str], custom: dict[str, str], use_grammar: bool = True,
                 wake: bool = True, extra: list[str] = ()):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        if not model_path.exists():
            raise SystemExit(f"Speech model not found at {model_path}. Run ./install.sh first.")
        self.model = model = Model(str(model_path))
        self.Rec = KaldiRecognizer
        self.wake_phrase, self.max_seconds, self.q, self.custom = wake_phrase, max_seconds, q, custom
        self.grammar: list[str] = []          # sentences we know, for snap()
        self.of_the_moment: list[str] = []    # extra sentences for the next listen(): the front app's menus
        self.command_grammar = None           # None = no grammar: free listening for commands too
        self.partial, self.partial_blocks, self.partial_peak = "", 0, 0.0    # see wake_settled()
        self.free_read = None                  # see listen(check=True)
        self.ended, self.waited = 0.0, 0.0    # when you last stopped talking; see _timed()
        if use_grammar:
            known = lambda phrase: all(w == "[unk]" or model.vosk_model_find_word(w) >= 0
                                       for w in phrase.split())
            unknown = sorted({w for n in app_names for w in n.split() if not known(w)})
            if unknown:   # brand names the model can't hear: give them a sound-alike in [aliases]
                print(f"Speech model doesn't know: {', '.join(unknown)} (add sound-alike [aliases] if needed)")
            phrases = grammar_phrases(app_names, list(custom), extra)
            self.known = known
            phrases = [p for p in dict.fromkeys(phrases) if known(p)]
            self.grammar = [p for p in phrases if "[unk]" not in p]
            self.wake_too, self.base = wake, phrases
            self.command_grammar = self._grammar_json(phrases)

    def _grammar_json(self, phrases: list[str]) -> str:
        # The same sentences after the wake phrase, so "hey mini what time is it" is read in one go.
        woken = [f"{self.wake_phrase} {p}" for p in phrases] if self.wake_too else []
        return json.dumps(phrases + woken + ["[unk]"])

    def sentences(self) -> list[str]:
        """Everything the command grammar knows right now (for snap)."""
        return self.grammar + self.of_the_moment

    def new_wake(self):
        known = [p for p in lookalikes(self.wake_phrase)
                 if all(self.model.vosk_model_find_word(w) >= 0 for w in p.split())]
        rec = self.Rec(self.model, RATE, json.dumps([self.wake_phrase, *known, "[unk]"]))
        rec.SetWords(True)                    # word start times: to cut audio at the wake phrase
        return rec

    def new_cut_in(self):
        """A recognizer for while Mini talks: only "stop" and the wake phrase (plus sound-alikes
        that soak up Mini's own voice coming back through the mic)."""
        known = [p for p in [*CUT_IN, self.wake_phrase, f"{self.wake_phrase} stop", *lookalikes(self.wake_phrase),
                             *CUT_IN_DECOYS] if all(self.model.vosk_model_find_word(w) >= 0 for w in p.split())]
        rec = self.Rec(self.model, RATE, json.dumps([*dict.fromkeys(known), "[unk]"]))
        rec.SetWords(True)
        return rec

    def cut_in(self, result: dict, saying: str = "") -> str:
        """"stop" or the wake phrase if `result` holds one said with confidence, else "".
        A word Mini is saying itself ("Stopping the music") doesn't count: that's its own echo."""
        words = result.get("result", [])
        said, own = [w["word"] for w in words], saying.lower()
        for phrase in (self.wake_phrase, *CUT_IN):
            n = len(phrase.split())
            if any(w in own for w in phrase.split() if w not in self.wake_phrase.split()):
                continue
            for i in range(len(said) - n + 1):
                if " ".join(said[i:i + n]) == phrase and all(w.get("conf", 1) >= self.min_conf for w in words[i:i + n]):
                    return "stop" if phrase in CUT_IN else phrase
        return ""

    def set_of_the_moment(self, phrases: list[str]) -> None:
        """Sentences that only make sense now, like the menu items of the app in front
        ("quick export as png"): without them the grammar hears the nearest known sentence."""
        if self.command_grammar is None:
            return
        self.of_the_moment = [p for p in dict.fromkeys(phrases) if p not in self.grammar and self.known(p)]

    def _command(self):
        if self.command_grammar is None:
            rec = self.Rec(self.model, RATE)
            rec.SetWords(True)                # word end times: see _timed()
            return rec
        rec = self.Rec(self.model, RATE, self._grammar_json(self.base + self.of_the_moment)
                       if self.of_the_moment else self.command_grammar)
        rec.SetWords(True)                    # per-word confidence: see weak()
        return rec

    def wake_settled(self, partial: str, block: bytes) -> bool:
        """Has it been quiet for WAKE_SETTLE_BLOCKS since the wake phrase ended what's heard
        (one call per block)? Then it's just "hey mini" and you're waiting: no need to sit out
        Vosk's ~0.8 s. Quiet: well below the loudest block of what you said."""
        text = json.loads(partial).get("partial", "")
        level = float(np.sqrt(np.mean(np.frombuffer(block, dtype=np.int16).astype(np.float32) ** 2)))
        self.partial_peak = max(level, self.partial_peak * 0.98)    # your voice, fading over ~2 s
        if text != self.partial:
            self.partial, self.partial_blocks = text, 0
        self.partial_blocks = self.partial_blocks + 1 if level < self.partial_peak * WAKE_QUIET else 0
        wake = self.wake_phrase.split()
        return self.partial_blocks == WAKE_SETTLE_BLOCKS and text.split()[-len(wake):] == wake

    def wake_start(self, result: dict) -> float | None:
        """When the wake phrase began (seconds since the recognizer's last reset), or None."""
        words = [w["word"] for w in result.get("result", [])]
        wake = self.wake_phrase.split()
        for i in range(len(words) - len(wake) + 1):
            if words[i:i + len(wake)] == wake:
                conf = min(w.get("conf", 1) for w in result["result"][i:i + len(wake)])
                # Said again right after a near miss (a bit far away, music on): that's someone calling.
                again = conf >= NEAR_MISS and time.time() - self.near_miss < NEAR_MISS_SECONDS
                if conf >= self.min_conf or again:
                    self.near_miss = 0
                    return result["result"][i]["start"]
                if conf >= NEAR_MISS:
                    self.near_miss = time.time()
                print(f"  (wake phrase ignored: only {conf:.2f} sure{'; say it again to wake me' if conf >= NEAR_MISS else ''})")
        return None

    def said_more(self, result: dict) -> bool:
        """Did the wake recognizer hear words after the wake phrase ("hey mini, what time is it")?"""
        words = [w["word"] for w in result.get("result", [])]
        wake = self.wake_phrase.split()
        return any(words[i:i + len(wake)] == wake and len(words) > i + len(wake) for i in range(len(words)))

    def listen(self, heard: list[bytes] | None = None, seconds: float | None = None,
               check: bool = False) -> tuple[str, list[bytes]]:
        """Reads `heard` (audio we already have), then the mic, until a sentence with a command in
        it ends, or `seconds` (default max_seconds) pass. A sentence that is only the wake phrase keeps it listening.
        `check`: also read it all without the command list, for sounds_like(), at no extra wait.
        Returns (command or "" or "[unk]", all audio read)."""
        rec = self._command()
        self.free_read = (self.Rec(self.model, RATE), []) if check else None
        audio = list(heard or [])
        for chunk in audio:
            self._read_free(chunk)
            if rec.AcceptWaveform(chunk) and (text := self.heard_command(self._timed(rec.Result(), audio))):
                return text, audio
        deadline = time.time() + (seconds or self.max_seconds)
        last, steady = "", 0                  # the partial result, and for how many quiet blocks it's held
        loudest = 0
        while time.time() < deadline:
            try:
                data = bytes(self.q.get(timeout=0.5))
            except queue.Empty:
                continue
            audio.append(data)
            self._read_free(data)
            level = int(np.abs(np.frombuffer(data, np.int16)).max())
            loudest = max(loudest, level)
            if rec.AcceptWaveform(data):
                if text := self.heard_command(self._timed(rec.Result(), audio)):
                    return text, audio
                last, steady = "", 0
                continue
            if self.command_grammar is None:
                continue
            partial = json.loads(rec.PartialResult()).get("partial", "")
            # Words unchanged *and* the mic quiet: Vosk's words lag behind, so "close photoshop" can
            # sit there while you're already saying "and spotify".
            quiet = level < max(QUIET_LEVEL, loudest * 0.12)
            last, steady = partial, (steady + 1 if partial == last and quiet else 0)
            # A whole command and nothing new since: don't wait for Vosk's long silence (~2.4 s after
            # words it doesn't know). Unknown words ("[unk]": a question) go on to free listening,
            # which keeps reading the mic if you go on talking. FinalResult still gives the per-word
            # confidence that weak() checks.
            if steady * BLOCK / RATE >= (EARLY_SECONDS if self.complete(partial) else
                                         UNKNOWN_QUIET if "[unk]" in partial else float("inf")):
                if text := self.heard_command(self._timed(rec.FinalResult(), audio)):
                    return text, audio
                last, steady = "", 0
        return self.heard_command(self._timed(rec.FinalResult(), audio)), audio

    def complete(self, partial: str) -> bool:
        """Is this partial result a whole command, safe to take before the pause ends? Not one whose
        words can go on ("remind me…", "open spotify and…")."""
        text = self.strip_wake(partial)
        return (bool(text) and "[unk]" not in partial and text in self.sentences()
                and not text.startswith(OPEN_ENDED) and not text.startswith("and ")
                and text.split()[-1] not in UNFINISHED)

    def _timed(self, raw: str, audio: list[bytes]) -> dict:
        """The result, noting when you stopped talking (`ended`) and how long the recognizer then
        waited for silence before it was sure you were done (`waited`), for main.py's timing."""
        result = json.loads(raw)
        if words := result.get("result"):
            self.waited = max(0.0, len(audio) * BLOCK / RATE - words[-1]["end"])
            self.ended = time.time() - self.waited - self.q.qsize() * BLOCK / RATE
        return result

    def heard_command(self, result: dict | str) -> str:
        """A recognizer result -> the command, "" (nothing yet: silence or only the wake phrase),
        or "[unk]" (you said something, but not a command Mini knows)."""
        raw = result if isinstance(result, str) else result.get("text", "")
        if text := self.strip_wake(raw):
            if not self.grammar:              # free listening: take it as it is
                return text
            if self.weak(result):             # a question pressed into command words
                return "[unk]"
            if not re.search(r"\b(and|then|also)\b", text):   # several commands: keep them all
                text = snap(text, self.sentences())
            # The grammar forces any speech into its own words ("how tall is the eiffel tower" ->
            # "how tool is the"). Only trust it if that's a sentence we know or a real command
            # (or several: "what is the weather and close photoshop").
            known = lambda p: p in self.grammar or p in self.of_the_moment or not parse(p, self.custom).fallback
            parts = re.split(r"\s+(?:and then|and|then|also)\s+", text)
            return text if known(text) or all(map(known, parts)) else "[unk]"
        i = f" {raw} ".find(f" {self.wake_phrase} ")
        rest = raw[i + len(self.wake_phrase):] if i >= 0 else raw
        return "[unk]" if "[unk]" in rest else ""

    def weak(self, result: dict | str) -> bool:
        """Is the grammar's sentence a guess? "what's the latest deepseek model" comes out as
        "what's the [unk]", which snap() would turn into "what's the time". A command with unknown
        words in it is only real if its known words are a command by themselves ("how is the
        weather [unk]"), or if the unknown words are meant (open-ended: "remind me [unk]")."""
        words = [] if isinstance(result, str) else result.get("result", [])
        if not words:                         # no word details: only the text to go on
            words = [{"word": w} for w in result.split()] if isinstance(result, str) else []
        said, wake = [w["word"] for w in words], self.wake_phrase.split()
        start = max((i + len(wake) for i in range(len(said)) if said[i:i + len(wake)] == wake), default=0)
        words = words[start:]
        text = " ".join(w["word"] for w in words)
        if not words or text.startswith(OPEN_ENDED):
            return False
        if "[unk]" in text:
            known = " ".join(text.replace("[unk]", " ").split())
            return not known or parse(known, self.custom).fallback
        return min(w.get("conf", 1) for w in words) < self.command_conf

    def _read_free(self, chunk: bytes) -> None:
        if self.free_read and self.free_read[0].AcceptWaveform(chunk):
            self.free_read[1].append(json.loads(self.free_read[0].Result())["text"])

    def sounds_like(self, command: str, audio: list[bytes]) -> bool:
        """Does `audio`, read without the command list, look like `command`? That list squeezes any
        sentence into the nearest command ("oh so it's going to be rainy today" -> "open music").
        The command somewhere in it: real ones score 73+ even misheard ("close spotted fi"), talk at
        most ~62 (measured on 4 voices).
        Uses listen(check=True)'s reading when there is one (reading it now costs ~0.15 s per second)."""
        if not self.free_read:
            self.free_read = (self.Rec(self.model, RATE), [])
            for chunk in audio:
                self._read_free(chunk)
        rec, parts = self.free_read
        self.free_read = None
        parts.append(json.loads(rec.FinalResult())["text"])
        return fuzz.partial_ratio(command, " ".join(parts)) >= SOUNDS_LIKE

    def finish_sentence(self, audio: list[bytes], apple: bool | None = None, patient: bool = False) -> str:
        """Transcribe `audio` without a grammar and keep reading the mic while you're still
        talking: the command grammar can stop at a short pause halfway a reminder message.
        A sentence that isn't finished ("...and", "so um") gets extra time; `patient` (a
        conversation) gives every pause some. Adds what it read to `audio`.
        With `apple` (default: the setting), Apple's on-device recognizer has the last word."""
        rec = self.Rec(self.model, RATE)
        parts = []
        for chunk in audio:
            if rec.AcceptWaveform(chunk):
                parts.append(json.loads(rec.Result())["text"])
        deadline = time.time() + self.max_seconds * (2 if patient else 1)
        quiet_since = None
        while time.time() < deadline:
            if json.loads(rec.PartialResult()).get("partial"):            # mid-sentence
                quiet_since = None
            else:                                                       # a pause: done, or thinking?
                words = " ".join(parts).split()
                hold = HOLD_UNFINISHED if words and words[-1] in UNFINISHED else HOLD_TALK if patient else 0
                quiet_since = quiet_since or time.time()
                if time.time() - quiet_since >= hold:
                    break
            try:
                data = bytes(self.q.get(timeout=0.1))
            except queue.Empty:
                continue
            audio.append(data)
            if rec.AcceptWaveform(data):
                parts.append(json.loads(rec.Result())["text"])
        parts.append(json.loads(rec.FinalResult())["text"])
        text = " ".join(" ".join(parts).split())
        if (self.apple if apple is None else apple) and text:   # Vosk found the end; Apple reads it better
            try:
                return " ".join(re.sub(r"[^\w\s']", " ", helpers.transcribe(audio).lower()).split())
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                print(f"  (Apple speech recognition: {e}; using Vosk)")
        return text

    def drop_wake(self, text: str) -> str:
        """Free transcription may spell the wake phrase oddly ("hey many"): drop it if it's close."""
        words, n = text.split(), len(self.wake_phrase.split())
        if len(words) >= n and fuzz.ratio(" ".join(words[:n]), self.wake_phrase) >= 60:
            words = words[n:]
        return " ".join(words)

    def strip_wake(self, text: str) -> str:
        """'[unk] hey mini what time is it' -> 'what time is it'"""
        text = " ".join(text.replace("[unk]", " ").split())
        i = f" {text} ".find(f" {self.wake_phrase} ")
        return text[i + len(self.wake_phrase):].strip() if i >= 0 else text
