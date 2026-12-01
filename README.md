# HOMEBASE 👏👏

A tiny, offline, clap-and-voice home assistant for macOS. Clap twice, say a command. No cloud, no account, no always-loaded AI model: it runs happily next to Premiere and Photoshop on an 8 GB Mac.

- **🗣️ "Hey mini, …"**: say the wake word and a command in one go ("hey mini, what time is it"), or say "hey mini", wait for its answer ("Yes, sir?"), then the command. The wake word costs about 1% of one CPU core, and you can change it in `[wake]`.
- **👏👏 Clap twice**: wake the Mac: screen on, plus a greeting if you were away
- **"hey mini, shut down"** (or "goodnight"): closes your apps (except the ones in `keep_open`), mutes and turns the screen off. Apps with unsaved work still ask you to save, so nothing gets lost. You can also put it on a triple clap in Settings (with a 5-second countdown you cancel by clapping twice); that's off by default because claps go off by accident.

- **"open premiere pro"**, "launch photoshop", "start the editor": opens apps, fuzzy-matched, so "premier pro" works too
- **"close photoshop"**
- **"work mode"**, "edit mode", "chill mode": open a set of apps at once, each on its own screen if you like
- **"volume up / down"**, "mute", "unmute"
- **"what time is it"**
- **"remind me in twenty minutes to check the export"**, "remind me to call mom in an hour", "remind me at five thirty pm to post the short"
- **"set a timer for ten minutes"**, "timer for half an hour"
- **"what are my reminders"**, "clear my reminders"
- **"go to sleep"**: screen off · **"lock"**: lock screen · **"never mind"**
- **"next song"**, "pause the music", "play music", **"what's playing"**: Spotify
- **"how much space is left"**: free disk space. It also warns you once when the disk drops below `warn_gb`.
- **"new project retro mac"**: makes `~/Movies/Projects/Retro Mac/` with footage/audio/graphics/music/exports folders, copies your Premiere template (if you set one) and opens it
- **"Your export … is done"**: said automatically when a new render in a watched folder (by default every project's `exports`) stops growing
- **"how's the traffic to work"**, "how long to get home", **"where's the nearest supermarket"**: travel times with live traffic and places nearby, through Apple Maps (free, no API key or account). Set your home and work address in the panel's Settings (they stay in your `config.local.toml`; they're sent to Apple only when you ask). The small Swift helper for this builds itself the first time.
- **Control inside apps** (Accessibility permission, asked once): say a menu item of the app in front, like **"save"**, "undo", "new tab", **"export media"** or "click file > new window". Risky items (delete, quit, send…) ask "Say yes to confirm" unless you said their exact name.
- **"run add artwork"**: runs one of your Apple Shortcuts (made in the Shortcuts app), so anything with a Shortcuts action (HomeKit lights, Notes, many apps) works by voice. Modes can run shortcuts too.
- **Schedules**: repeating announcements like "Time to post your Short" every Monday and Thursday at 18:00 (`[[schedule]]` in `config.toml`)
- When you come home after being away (30+ minutes idle), the first double clap wakes the screen and greets you.

Reminders ring with a sound, show a notification and are read out loud. They are saved, so they survive a restart. Set `also_apple_reminders = true` in `config.toml` to put them in Apple's Reminders app too, so they show up on your iPhone (macOS asks for permission the first time).

Everything runs **offline** on the Mac. Speech recognition uses Vosk (a ~40 MB model), so no big AI model is needed.

## Install (once)

Needs macOS and Python 3.11+ (`brew install python`, see https://brew.sh). A USB mic helps but the built-in one works.

```bash
git clone <this repo> homebase && cd homebase
./install.sh           # asks: terminal only, or with the menu bar UI? Then sets everything up
                       # (.venv, the ~40 MB speech model, the ~100 MB Piper voice)
```

## Use

```bash
./run.sh --calibrate   # clap, talk and type: shows what counts as a clap
./run.sh               # start listening
./run.sh --type        # test commands by typing, no mic needed
./run.sh --apps        # list every app it can open
./run.sh --do "work mode"   # run one command (sent to the running HOMEBASE if it's up)
./autostart.sh on      # start automatically at login (off to undo)
```

**Calibrating:** `--calibrate` prints every loud sound and whether it counts as a clap:

```
👏 clap   loud 0.98   32 ms  sharpness 1.41
   sound  loud 0.52   96 ms  sharpness 0.06 ← too dull (voice?)
```

Clap, talk and type for a bit. If claps are missed, lower `threshold` (loudness) or `min_sharpness`. If talking or typing counts as claps, raise them.

**Microphone permission:** the first time, macOS asks whether Terminal may use the microphone. Allow it. With autostart, if nothing happens, check System Settings → Privacy & Security → Microphone.

**Brand names:** at start-up HOMEBASE lists the app names the speech model can't hear (like "WhatsApp"). Give those a sound-alike in `[aliases]`, e.g. `"whats app" = "WhatsApp"`.

**Pick your mic:** HOMEBASE uses the system's default input. Choose your USB mic in System Settings → Sound → Input.

## Optional: AI for questions and anything it didn't understand

Off by default, so HOMEBASE stays offline. Turn it on with `ai = true` in `[features]`. Then:

- **"hey mini, ask how many frames is three seconds at 24 fps"** gets a short spoken answer
- **"hey mini, let's talk"** starts a conversation: ask follow-up questions without saying "hey mini" again, end with "thanks", "that's all" or by staying quiet. Commands still work in between ("pause the music" runs locally, no tokens). Each turn sends only a short prompt and the last few turns (roughly 150–500 tokens in, under 150 out), not the full command list. The conversation stays in memory and is forgotten when it ends or after 2 idle minutes; the token count per turn is printed in the log
- anything HOMEBASE doesn't understand goes to the AI too. It can answer, or pick one of HOMEBASE's own commands (e.g. "I can't hear anything" → volume up). It can **never** run goodnight or your commands with `run`, and it can't do anything you couldn't say yourself.

Supported: **Claude**, **ChatGPT** and **DeepSeek** (Ollama, free and local, is coming). They're tried in the order of `[ai] providers`. Add an API key once; it's stored in the macOS Keychain, not in `config.toml`:

```bash
./install.sh --claude          # only for Claude: installs the Anthropic SDK
./run.sh --set-key claude      # or: openai, deepseek
```

Only the *text* of what you said is sent to the AI company, never audio. Each question costs a fraction of a cent on your own account with that provider.

## The UI: menu bar icon + web panel

Choose it when `./install.sh` asks (or `./install.sh --ui`; `--terminal` skips it). Both are as light as possible:

- **Menu bar icon** (∿): a tiny native app (one Swift file, ~110 KB, ~12 MB RAM). It shows whether HOMEBASE is listening, has a **Pause microphone** switch (the mic really closes, so macOS's orange dot goes away), your modes, upcoming reminders and "Type a command…". It does nothing itself; it talks to HOMEBASE.
- **Web panel** at http://127.0.0.1:8765: one 6 KB HTML file served by HOMEBASE itself, with no extra packages. It has buttons for your modes, a command box, reminders and recent activity. It costs nothing while it's closed, and later it'll work from your phone too.

The panel has five tabs: **Dashboard**, **Modes** (make, edit and delete modes, pick apps from the ones you have), **Reminders** (add and delete), **Activity**, and **Settings** (your name, voice, wake phrase, microphone, what claps do, every feature switch, and the AI: which providers, in which order, their models, and their API keys, which go straight into the macOS Keychain). Saving writes only what you changed to `config.local.toml`, then HOMEBASE restarts for a moment so everything takes effect. For safety, the panel can't create shell (`run`) commands or change the HTTP host/token; those stay in the config file.

Rebuild the menu bar app any time with `./ui/build.sh`. `./autostart.sh on` starts it at login together with HOMEBASE.

## Trigger it from anything: Stream Deck, scripts, Shortcuts

Every command also works without clapping:

```bash
./run.sh --do "work mode"
curl -X POST http://127.0.0.1:8765/do -H "Content-Type: application/json" -d '{"text": "chill mode"}'
```

**Stream Deck:** add a *System → Open* button pointing to a tiny script, e.g. `~/homebase-work.command`:

```bash
#!/bin/bash
~/homebase/run.sh --do "work mode"
```

(make it runnable once with `chmod +x ~/homebase-work.command`).

The endpoint only listens on this Mac. It only accepts JSON, so a website open in your browser can't send it commands. To reach it from your phone over Tailscale, set `[http] host` and a `token`, then send the token as an `X-Homebase-Token` header. Turn it off with `http = false` in `[features]`.

## Make it yours: `config.toml`

**Turn features on or off** in `[features]`: apps, volume, time, screen, reminders, goodnight, welcome. A feature that's off isn't loaded and its commands are ignored.

**Choose what claps do** in `[clap]`: `double = "listen"` waits for a voice command, any other text runs that command straight away (`double = "work mode"`), and `""` turns a pattern off. If no clap is set to `"listen"`, the speech model is never loaded, which saves about 150 MB of RAM.

**Add your own commands** in `[commands]`:

```toml
[commands.exports]
phrases = ["open my exports", "show exports"]   # extra ways to say it ("exports" and "exports mode" always work)
say = "Here are your exports."
open = ["Finder"]                                # apps to open
run = "open ~/Movies"                            # a Terminal command (runs as you)
```

Your commands win over built-in ones with the same phrase.

**Put a mode's apps on their screens** (for more than one display): `screens = {"Adobe Photoshop 2026" = 1, "Spotify" = 2}` in the mode, using the same names as in `open`. Screen 1 is the main display (the one with the menu bar), then the others from left to right. HOMEBASE opens the apps, waits for each window (up to a minute), then moves it there, keeping its size (shrunk to fit). Easiest: in the panel's **Modes** tab, put the apps where you want them, click **Remember which screen they're on now**, then **Save mode**; or pick a screen per app. With one display, or a screen that's unplugged, the apps just open normally. Needs Accessibility permission, like menu control.

More settings:

- `voice` / `rate`: the macOS voice and its speed. Try `say -v '?'` in Terminal for the list (Daniel, Fred, Ralph, Zarvox...)
- `tts`: two offline voices, picked in the panel (Settings → Voice):
  - **Piper** (light, the default, ~100 MB in `models/`): loads per sentence, so it holds no RAM in between.
  - **Kokoro** (realistic, `./install.sh --kokoro`, ~120 MB): sounds the most human, but uses ~300 MB of RAM while talking (freed 2 minutes later) and takes about a second before it starts on an M1. It plays each sentence while making the next.
- `greeting`: what it says when you come home
- `[aliases]`: your own names for apps ("editor" → VS Code)
- `[goodnight]`: countdown length, which apps stay open, mute and screen off
- `sounds/`: replace `reminder.wav` and `goodnight.wav` with your own sounds

New apps you install later are picked up automatically after a restart.

## Tips

- The Mac must be **awake** to hear you. HOMEBASE keeps the Mac awake while the screen sleeps. An M1 mini uses only a few watts like that.
- False triggers? Raise `threshold` or lower `max_clap_length`.
- Missed claps? Lower `threshold`, or put the mic closer.

## Contributing

Issues and pull requests are welcome. Keep it light and offline-first.

```bash
python3 tests/test_all.py   # no mic or Mac needed; prints ✓/✗ and FAILS: n
./.venv/bin/python tests/test_voice.py   # macOS: speaks test commands into the real listening loop
./run.sh --type --dry-run   # try commands without touching your Mac
```

How it's laid out (`homebase/`):

- `main.py`: the main loop, command handling, goodnight, reminder thread
- `clap.py`: clap detection · `commands.py`: sentence → intent (plain rules, no AI)
- `apps.py`: finds and fuzzy-matches apps · `reminders.py`: reminder/timer parsing and storage
- `schedule.py`: repeating announcements · `exports.py`: finished-render watcher · `projects.py`: new project folders
- `voice.py`: speech recognition (wake word, grammar, listening) · `ai.py`: optional AI providers
- `settings.py`: what the panel may change, checked and saved · `maps.py` + `ui/Maps.swift`: Apple Maps · `server.py`: the local HTTP endpoint · `panel.html`: the web panel · `ui/HomebaseMenu.swift`: the menu bar app · `actions.py`: everything that touches macOS (the one file a Linux port would swap)

## License

MIT, see [LICENSE](LICENSE).
