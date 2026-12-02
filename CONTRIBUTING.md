# Contributing to Mini

Issues and pull requests are welcome. Keep changes small and readable, and English only.
Run both checks before sending a pull request:

```bash
./.venv/bin/python tests/test_all.py
./.venv/bin/python tests/test_voice.py
```

To see how well Mini understands speech (not a pass/fail test, a measurement):

```bash
./.venv/bin/python tests/bench_speech.py --quick
```

## Write a skill

A skill is one folder in `mini/skills/`: the sentences it understands, what it does, its switch in the
panel and how the AI may use it. Mini finds every folder there by itself, so nothing else needs
changing, and a skill that's left out (or switched off) adds nothing. A folder holds:

- `module.toml`: what the installer reads (name, label, about, default, online; optional `pip`,
  `models`, `helpers`, `permissions`, `needs`). See `mini/skills/__init__.py` for every field.
- `__init__.py`: the code.
- `test_<name>.py`: its checks (`tests/test_all.py` finds them).

Optional parts (a timer tick, AI prompt context, settings, panel data, Health rows…) are listed in
`mini/skills/__init__.py`. This is `mini/skills/time/__init__.py`, a whole skill:

```python
"""The time: "what time is it"."""
import re
from datetime import datetime

from ...commands import Intent, only_words_of

FEATURE = "time"                       # its switch under [features] (on unless turned off)
HELP = ("Time", "“What time is it”",   # label and switch text in the panel
        "tell the time",               # for "hey mini, what can you do?"
        ["what time is it"])           # examples on the panel's Commands page
PHRASES = ["what time is it", "what's the time", "what is the time", "time"]   # the speech grammar
WORDS = {("time",): "current clock"}   # extra words a near-miss may use ("what's the current time")
AI = "what time is it"                 # how the AI should write the command
ACTIONS = ["time"]                     # the intents it handles


def parse(t: str, guard: bool = True) -> Intent | None:
    """`t` is lowercase, without punctuation or "hey mini, please". None: not mine."""
    if re.search(r"\btime\b", t) and (not guard or only_words_of(t, ("time",))):
        return Intent("time")
    return None


def handle(a, intent: Intent) -> None:
    """`a` is the running Assistant: a.say(), a.mac (macOS actions), a.cfg, a.count()…"""
    a.say(datetime.now().strftime("It is %-H:%M"))
```

Tips:

- **PHRASES** are whole sentences. The speech model hears a short list of known sentences far
  better than loose words, so list the usual ways to say it. Words the model doesn't know are
  dropped (Mini prints them at start-up).
- **parse()** should only claim sentences that are clearly yours. A single keyword ("time",
  "rain") also appears in questions ("what time is the meeting"); `only_words_of(t, key)` checks
  that every word belongs to your phrases or `WORDS`, so questions go to the AI instead.
- Skills are tried by `ORDER` (default 50), then name, before "open/close <app>". Reminders, maps,
  projects, shortcuts and menus use a lower `ORDER` to go first. Two skills shouldn't claim the same
  sentence. Words that look like an app name but may be yours ("export media") go to `fallback()`.
- Anything online or slow: say so in the switch text, and count requests with `a.count("name")`
  if they cost money or have limits.
- Add a test file next to it, `mini/skills/<name>/test_<name>.py` (copy the four header lines from another
  skill's test, then `check(...)` and `finish()`; `tests/test_all.py` runs it by itself): your phrases parse to your intent, and `handle()` says
  the right thing (with `dry_run=True`, nothing on the Mac changes).

The AI itself is a module (`mini/skills/ai`): questions, words Mini doesn't know (`unknown()`),
conversation mode and AI mode "always" (`first()`). Left out or off, Mini is fully offline.
Voices and AI providers are modules too, without `parse`/`handle`: a voice (`mini/skills/piper`,
`kokoro`) has `voice(a)`, an AI provider (`ollama`, `claude`, `openai`, `deepseek`) has `chat()` and
`models()`. Their packages and model files are in `module.toml`, so the installer only fetches the ones
you pick, and one that isn't installed isn't shown. See `mini/skills/__init__.py`.
