"""Plain checks: clap detector"""
from common import *  # noqa: F401,F403

# ── clap detector (synthetic audio, 16 kHz, 512-sample blocks) ──
RATE, BLOCK = 16000, 512


def run_claps(times, length=0.01, seconds=3.0, level=25000, bed=None, tone=False):
    """Claps are bursts of noise (sharp); tone=True makes voice-like low bursts instead."""
    rng = np.random.default_rng(0)
    audio = rng.normal(0, 300, int(RATE * seconds))
    if bed:                                   # (start, end, level): steady talking-like hum
        n = int(bed[1] * RATE) - int(bed[0] * RATE)
        audio[int(bed[0] * RATE):int(bed[1] * RATE)] += bed[2] * np.sin(np.arange(n) * 2 * np.pi * 180 / RATE)
    for t in times:
        a, n = int(t * RATE), int(length * RATE)
        burst = np.sin(np.arange(n) * 2 * np.pi * 220 / RATE) if tone else np.clip(rng.normal(0, 0.4, n), -1, 1)
        audio[a:a + n] = level * burst
    audio = np.clip(audio, -32768, 32767).astype(np.int16)
    det = ClapDetector(RATE, BLOCK)
    return [e for i in range(0, len(audio) - BLOCK, BLOCK) if (e := det.feed(audio[i:i + BLOCK]))]


check("clap: double", run_claps([0.5, 0.9]), ["double"])
check("clap: triple", run_claps([0.5, 0.9, 1.3]), ["triple"])
check("clap: single ignored", run_claps([0.5]), [])
check("clap: too far apart", run_claps([0.5, 1.8]), [])
check("clap: long noise ignored", run_claps([0.5, 0.9], length=0.5), [])
check("clap: typing burst (6 taps) ignored", run_claps([0.3, 0.5, 0.7, 0.9, 1.1, 1.3]), [])
check("clap: loud syllables while talking ignored",
      run_claps([0.6, 1.0], length=0.08, level=16000, bed=(0.3, 1.5, 6000), tone=True), [])
check("clap: loud word starts after silence ignored (too dull)",
      run_claps([0.5, 0.9], length=0.06, level=20000, tone=True), [])

finish()
