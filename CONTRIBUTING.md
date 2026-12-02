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

A skill is one file in `mini/skills/`: the sentences it understands, what it does, its switch in the
panel and how the AI may use it. Mini finds every file in that folder by itself, so nothing else needs
changing. This is `mini/skills/time.py`, a whole skill:

```python
"""The time: "what time is it"."""
import re
from datetime import datetime

from ..commands import Intent, only_words_of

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
- Skills are tried in file-name order, after reminders, maps, projects, menus and shortcuts, and
  before "open/close <app>". Two skills shouldn't claim the same sentence.
- Anything online or slow: say so in the switch text, and count requests with `a.count("name")`
  if they cost money or have limits.
- Add a test file, `tests/test_<name>.py` (`from common import *`, `check(...)`, then `finish()`; `tests/test_all.py`
  runs it by itself): your phrases parse to your intent, and `handle()` says
  the right thing (with `dry_run=True`, nothing on the Mac changes).
