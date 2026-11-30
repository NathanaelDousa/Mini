# HOMEBASE 👏👏

A tiny, offline, clap-and-voice home assistant for macOS. Clap twice, say a command. No cloud, no account, no always-loaded AI model: it runs happily next to Premiere and Photoshop on an 8 GB Mac.

- **👏👏 Clap twice**: hear a blip, then say a command
- **👏👏👏 Clap three times**: goodnight. You get 5 seconds to cancel by clapping twice. Then it closes your apps (except the ones in `keep_open`), mutes and turns the screen off. Apps with unsaved work still ask you to save, so nothing gets lost.

- **"open premiere pro"**, "launch photoshop", "start the editor": opens apps, fuzzy-matched, so "premier pro" works too
- **"close photoshop"**
- **"work mode"**, "edit mode", "chill mode": open a set of apps at once
- **"volume up / down"**, "mute", "unmute"
- **"what time is it"**
- **"remind me in twenty minutes to check the export"**, "remind me to call mom in an hour", "remind me at five thirty pm to post the short"
- **"set a timer for ten minutes"**, "timer for half an hour"
- **"what are my reminders"**, "clear my reminders"
- **"goodnight"**: the same as a triple clap, without the countdown
- **"go to sleep"**: screen off · **"lock"**: lock screen · **"never mind"**
- When you come home after being away (30+ minutes idle), the first double clap wakes the screen and greets you.

Reminders ring with a sound, show a notification and are read out loud. They are saved, so they survive a restart. Set `also_apple_reminders = true` in `config.toml` to put them in Apple's Reminders app too, so they show up on your iPhone (macOS asks for permission the first time).

Everything runs **offline** on the Mac. Speech recognition uses Vosk (a ~40 MB model), so no big AI model is needed.

## Install (once)

Needs macOS and Python 3.11+ (`brew install python`, see https://brew.sh). A USB mic helps but the built-in one works.

```bash
git clone <this repo> homebase && cd homebase
./install.sh           # makes .venv, installs packages, downloads the ~40 MB Vosk model
```

## Use

```bash
./run.sh --calibrate   # clap a few times and watch the numbers
./run.sh               # start listening
./run.sh --type        # test commands by typing, no mic needed
./run.sh --apps        # list every app it can open
./run.sh --do "work mode"   # run one command (sent to the running HOMEBASE if it's up)
./autostart.sh on      # start automatically at login (off to undo)
```

**Calibrating:** in `--calibrate` mode, note the peak of your claps (say 0.6) and the peak of normal room noise and talking (say 0.15). Set `threshold` in `config.toml` between them, for example 0.35.

**Microphone permission:** the first time, macOS asks whether Terminal may use the microphone. Allow it. With autostart, if nothing happens, check System Settings → Privacy & Security → Microphone.

**Pick your mic:** HOMEBASE uses the system's default input. Choose your USB mic in System Settings → Sound → Input.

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

More settings:

- `voice`: robot voice. Try `say -v '?'` in Terminal for the list (Zarvox, Trinoids, Fred, Ralph...)
- `greeting`: what it says when you come home
- `[aliases]`: your own names for apps ("editor" → VS Code)
- `[goodnight]`: countdown length, which apps stay open, mute and screen off
- `sounds/`: replace `listen.wav`, `reminder.wav` and `goodnight.wav` with your own sounds

New apps you install later are picked up automatically after a restart.

## Tips

- The Mac must be **awake** to hear you. HOMEBASE keeps the Mac awake while the screen sleeps. An M1 mini uses only a few watts like that.
- False triggers? Raise `threshold` or lower `max_clap_length`.
- Missed claps? Lower `threshold`, or put the mic closer.

## Contributing

Issues and pull requests are welcome. Keep it light and offline-first.

```bash
python3 tests/test_all.py   # no mic or Mac needed; prints ✓/✗ and FAILS: n
./run.sh --type --dry-run   # try commands without touching your Mac
```

How it's laid out (`homebase/`):

- `main.py`: the main loop, command handling, goodnight, reminder thread
- `clap.py`: clap detection · `commands.py`: sentence → intent (plain rules, no AI)
- `apps.py`: finds and fuzzy-matches apps · `reminders.py`: reminder/timer parsing and storage
- `server.py`: the local HTTP endpoint · `actions.py`: everything that touches macOS (the one file a Linux port would swap)

## License

MIT, see [LICENSE](LICENSE).
