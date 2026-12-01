"""Clap pattern detection on a stream of audio blocks.

A clap = a sudden, loud, *short* burst. We look at the peak of every small audio
block: when it jumps above the threshold, a 'loud run' starts. If that run ends
quickly it was a clap; if it keeps going it was music or talking and is ignored.

A clap also has to come out of quiet (a loud syllable mid-sentence isn't), and it has to
be *sharp*: a clap is a burst of high-pitched noise, a voice is mostly low tones. Sharpness
is the energy of the sample-to-sample change divided by the energy of the sound: about
0.05 for speech, 0.5-1 for a clap on a laptop mic. That stops the start of a loud word counting as a clap.

Claps close together form a sequence. Once it has been quiet for `max_gap`
seconds, the sequence is reported: 2 claps -> "double", 3 -> "triple". More than 3
(typing on a laptop next to the mic, drumming) is ignored, so it can't trigger goodnight.
"""
from __future__ import annotations

import numpy as np


class ClapDetector:
    def __init__(self, samplerate: int, blocksize: int, threshold: float = 0.3,
                 min_gap: float = 0.12, max_gap: float = 0.8,
                 max_clap_length: float = 0.15, cooldown: float = 2.0, min_sharpness: float = 0.3):
        self.block_dur = blocksize / samplerate
        self.threshold = threshold
        self.min_gap, self.max_gap = min_gap, max_gap
        self.max_run = max(1, int(round(max_clap_length / self.block_dur)))
        self.cooldown = cooldown
        self.t = 0.0                 # stream time in seconds
        self.run = 0                 # length of current loud run, in blocks
        self.run_start = 0.0
        self.count = 0               # claps in the current sequence
        self.last_clap: float | None = None
        self.quiet_until = 0.0
        self.noise = 0.01            # slowly-tracked background level
        self.before = [0.0, 0.0]     # peaks of the 2 blocks (~64 ms) before this one
        self.clean_onset = False     # was it quiet just before the current loud run?
        self.min_sharpness = min_sharpness
        self.sharpness = 0.0         # of the first block of the current loud run
        self.last_sound: tuple | None = None   # (peak, ms, sharpness, counted) for --calibrate
        self.run_peak = 0.0

    @staticmethod
    def peak(block: np.ndarray) -> float:
        if block.dtype == np.int16:
            return float(np.abs(block.astype(np.int32)).max()) / 32768.0
        return float(np.abs(block).max())

    @staticmethod
    def sharp(block: np.ndarray) -> float:
        x = block.astype(np.float64)
        energy = float((x * x).sum())
        return float((np.diff(x) ** 2).sum()) / energy if energy else 0.0

    def reset(self) -> None:
        self.count, self.last_clap, self.run = 0, None, 0

    def feed(self, block: np.ndarray) -> str | None:
        """Feed one block. Returns "double" or "triple" when a clap pattern completes."""
        p = self.peak(block)
        now = self.t
        self.t += self.block_dur
        if p < self.threshold:
            self.noise = 0.995 * self.noise + 0.005 * p
        loud = p >= self.threshold and p >= self.noise * 6

        if loud:
            if self.run == 0:
                self.run_start = now
                self.clean_onset = max(self.before) < self.threshold * 0.5
                self.sharpness = self.sharp(block)
                self.run_peak = 0.0
            self.run_peak = max(self.run_peak, p)
            self.before = [self.before[1], p]
            self.run += 1
            if self.run > self.max_run:     # long noise breaks any sequence
                self.count, self.last_clap = 0, None
            return None

        self.before = [self.before[1], p]
        if self.run:                          # a loud run just ended
            was_clap = (self.run <= self.max_run and self.clean_onset
                        and self.sharpness >= self.min_sharpness)
            self.last_sound = (self.run_peak, round(self.run * self.block_dur * 1000), self.sharpness, was_clap)
            onset = self.run_start
            self.run = 0
            if was_clap and onset >= self.quiet_until:
                if self.last_clap is not None and onset - self.last_clap < self.min_gap:
                    pass                      # echo of the same clap
                elif self.last_clap is not None and onset - self.last_clap <= self.max_gap:
                    self.count += 1
                    self.last_clap = onset
                else:
                    self.count, self.last_clap = 1, onset
            return None

        # Quiet: has the sequence finished?
        if self.last_clap is not None and now - self.last_clap > self.max_gap:
            n = self.count
            self.count, self.last_clap = 0, None
            if n in (2, 3):
                self.quiet_until = now + self.cooldown
                return "triple" if n == 3 else "double"
        return None
