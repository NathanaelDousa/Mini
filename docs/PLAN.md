# Mini next — plan

One commit per phase. Both suites end with `FAILS: 0` at every commit:
`./.venv/bin/python tests/test_all.py` and `./.venv/bin/python tests/test_voice.py`.
English only. Nothing is downloaded without asking first. RAM matters (8 GB M1, shared with Premiere).

## Phase 0 — Favicon
An inline SVG data URI in `mini/panel.html` (`<link rel="icon">`), drawn from the logo symbol
`#i-logo` already in the page. Nothing loaded from the internet.

## Phase 1 — Understanding speech (most important)
**The bug.** "hey mini, what's the latest deepseek model" → the command grammar
(`Voice.listen` → `heard_command`) forces any speech into the nearest known sentence
("what is the weather"); `heard_command` trusts it because it is a known sentence, so
`hear()` never re-reads it freely, and in AI mode "always" the AI gets "what is the weather".

- **1a Bench** `tests/bench_speech.py`: ~60 sentences × several `say` voices (commands,
  one-breath "hey mini, …" commands, AI questions, call/background talk). For each: what the
  grammar heard (+ per-word confidence), what free listening heard, and the final text
  `hear()` returns. Prints a table and totals; `--json` saves a run so before/after compare.
  It drives `Voice` directly (no real-time fake mic), so a run takes ~1–2 minutes.
- **1b Don't force questions into commands.** `SetWords(True)` on the command recognizer;
  a grammar sentence whose words are weakly supported (mean conf below a measured cutoff)
  becomes `[unk]` → re-read freely. Measured on the bench, keeping real commands at 100%.
- **1c** When the AI will handle the text (mode "always" or the fallback), `hear()` passes the
  free transcription instead of the grammar sentence whenever the two disagree.
- **1d Better free-speech recognizer** for questions: compare a larger Vosk model
  (`vosk-model-en-us-0.22-lgraph`, ~128 MB) and Whisper (tiny.en / base.en via whisper.cpp or
  mlx-whisper) on bench accuracy, latency and RAM. Loaded only when needed, in its own
  process that quits when idle (like `mini/skills/kokoro`). **Ask the user before any download.**
  The small Vosk model stays for the wake word and commands.
- **1e Smarter matching**: example phrases per intent + fuzzy ranking as a fallback after
  `parse()` when it only guessed an app name (`fallback=True`) and no app matches. Bench
  numbers before/after go in this file.

## Phase 2 — Health and setup
`GET /health`: microphone (device; permission via a short open of the input stream),
Accessibility (`menus` helper), Automation (System Events/Spotify, via a harmless
`osascript`), AI keys (saved or not, never the key) and Ollama, voices installed (Piper,
Kokoro), Xcode tools (`xcrun --find swiftc`), disk, autostart (LaunchAgent plist present).
Each item: ok/warn, a short fix hint and, where possible, an `x-apple.systempreferences:` link.
Panel: a "Health" card. Then a first-run wizard in the panel: your name, mic level, clap
meter (ClapDetector), and a "say hey mini" test that shows the wake-word confidence
(`/setup/listen` endpoint that records a few seconds while Mini's own mic is paused).

## Phase 3 — Pause during calls
A Swift helper `ui/Calls.swift`: running call apps (FaceTime, zoom.us, Teams, WhatsApp,
Discord, Slack) + CoreAudio `kAudioDevicePropertyDeviceIsRunningSomewhere` on the default
input (another process is using the mic). Checked every few seconds in the background loop;
while a call is on, the wake word is ignored (claps and reminders still work). Shown in
`/status` (panel + `ui/MiniMenu.swift`). Setting `[wake] pause_in_calls` (on by default).
Mini's own input stream also makes the device "running", so the check counts only a call app
being in front-ish *and* the mic in use, or a call app with a known meeting window.

## Phase 4 — Usage counter
`ai.ask` returns usage per provider; Assistant adds it to `state.json` `usage[day]`
(tokens in/out per provider, maps and weather requests), keeps 30 days. A small price table in
`config.toml` `[ai.prices]` (USD per million tokens, editable) gives an estimated cost.
Panel card "Usage".

## Phase 5 — "what can you do?"
An intent `help`: a short spoken summary of the features that are on. A Commands page in the
panel listing what can be said, from the same examples as Phase 6.

## Phase 6 — Skills
`mini/skills/<name>.py` per feature: `PHRASES` (grammar), `EXAMPLES` (help/Commands page/AI
prompt), `FEATURE` + `LABEL`, `parse(t)` → Intent or None, `handle(assistant, intent)`.
`mini/skills/__init__.py` collects them. Migrated step by step where it shrinks code
(weather, disk, time, music, volume, screen…), keeping behaviour identical; the panel gets
feature labels from `/settings`. CONTRIBUTING.md: "write a skill".

## Phase 7 — "undo that"
A small undo stack on the Assistant: open app → quit it, close app → reopen, volume/mute →
restore previous level, a mode → quit the apps it opened. "undo that" / panel button.
("undo" alone stays the menu item of the app in front.)

## Phase 8 — Install and update
`./run.sh --update`: git pull, pip install -r requirements.txt, rebuild built helpers and
Mini.app, restart if running. `packaging/mini.rb` Homebrew formula draft. README install for
non-developers.

## Phase 9 — CI
`.github/workflows/test.yml` on `macos-latest`: `tests/test_all.py`. `test_voice.py` too,
with the small Vosk model (~40 MB) cached by `actions/cache` and downloaded from
alphacephei.com on a miss.

## Results

### Phase 1 bench (`tests/bench_speech.py`, 4 voices, AI mode "always")
"breath" = "hey mini, <sentence>" in one go; "pause" = "hey mini" … "Yes?" … sentence.

| | before | after |
|---|---|---|
| commands, one breath | 79/80 | 80/80 |
| commands, after a pause | 78/80 | 78/80 |
| near-misses ("turn the music off"), one breath | 28/32 | 31/32 |
| near-misses, after a pause | 28/32 | 31/32 |
| questions forced into a wrong command, one breath | 26/80 | 2/80 |
| questions forced into a wrong command, after a pause | 22/80 | 0/80 |
| questions reaching the AI after a pause, word accuracy | 70% | 85% |
| background/call talk that did something | 0/48 | 0/48 |

The bug: the grammar heard "what's the [unk]", `strip_wake` dropped the `[unk]`, and `snap`
completed it to "what's the time". Now a grammar sentence with unknown words is only trusted if
its known words are a command by themselves, and every word needs ≥0.8 confidence.

**1c, measured and dropped:** sending the free transcription to the AI whenever it disagrees with a
sure grammar sentence made commands after a pause fall from 78/80 to 58/80 ("pause the music" →
"cause the music"): the small model's free listening is worse than the grammar at commands. 1b
already sends the free text whenever the grammar is unsure. Worth retrying with the 1d recognizer.

**One breath stays strict:** "hey mini, <question>" in one go is ignored unless it starts with
"ask" (that rule stopped false wakes during calls). Questions work after the "Yes?".

### 1d: a better recognizer for questions
Measured so far (80 questions, 4 voices, M1):

| | words right | time per question | download | RAM |
|---|---|---|---|---|
| Vosk small, free listening (before) | 85% | 0.5 s | none | already loaded |
| Apple on-device (`[listen] free_speech = "apple"`) | 90% (more: it writes "2022" where the test expects "twenty twenty two") | 0.3 s | none | in a macOS service, not Mini |

With Apple on, the whole bench: near-misses 32/32 (was 31), commands 80/80 and 79/80, questions
80/80 reach the AI. It runs as a small app (`bin/MiniTranscribe.app`, built on first use) because
macOS gives Speech Recognition permission per app; nothing stays loaded in Mini.
Off by default (it asks for a permission); Settings → Listening switches it on.
Not compared yet, because they need a download first (asked, not done): Vosk
`vosk-model-en-us-0.22-lgraph` and Whisper tiny.en/base.en.

### Phases 2–9
- **2** `GET /health` + Health card (Settings), `GET /setup` + first-run wizard (mic level, clap
  meter, wake word confidence, your name). `POST /open` opens System Settings panes only.
- **3** `ui/Calls.swift` (CoreAudio per-process "using the mic", macOS 14+): a call app using the
  mic rests the wake word. Seen working on a real WhatsApp call during the tests. Zoom, Teams,
  FaceTime, Discord and Slack are matched by bundle id but not tried live.
- **4** Usage per day in `state.json` (30 days), `[ai.prices]` for the estimate, Usage card.
- **5** "what can you do?" (≈40 words) + Commands page, from one table (`commands.HELP`).
- **6** `mini/skills/`: weather, music, volume, time, disk. Same grammar; 3 of 1,351 test
  sentences parse differently (all edge cases, listed in the commit).
- **7** "undo that" / Undo button: apps opened/closed, volume and mute, a mode's apps.
- **8** `./run.sh --update`, `packaging/mini.rb` (draft), numbered install steps in the README.
- **9** `.github/workflows/test.yml`: both suites on `macos-latest`, the Vosk model cached.
  Both test files now use a fixed list of apps, so results don't depend on what's installed.
  Not run on GitHub yet (nothing pushed). The voice test needs the `say` voices Daniel and
  Fred on the runner; if a runner lacks them, that step fails while `test_all.py` still passes.
