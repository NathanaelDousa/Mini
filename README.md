# <img src="assets/mini-logo.png" alt="" width="36" height="36" align="texttop"> Mini

![Your Mac, hands-free. A voice prompt reads “Hey Mini, edit mode”](assets/mini-banner.webp)

**An offline-first voice and clap assistant for macOS.** Say “Hey Mini, edit mode” to open your editing apps, ask for a reminder while you work, or clap twice to wake your display. Mini recognizes speech on your Mac and runs everyday commands without an account or a cloud AI service.

[What's new](#whats-new) · [Quickstart](#quickstart) · [Demo](#demo) · [Voice commands](#voice-commands) · [Configuration](#configuration) · [Automation](#automation) · [Contributing](#contributing)

## What's new

- **Mini is an app:** the installer puts Mini.app in `~/Applications`, starts it at login and opens the dashboard with a setup checklist (microphone, automation, claps, voice). macOS asks for the microphone for “Mini”, not Terminal.
- **Kokoro is the default voice,** with Piper and then the macOS voice as backups.
- **Pick your features:** the installer asks which ones you want (news, maps, reminders, voices, AI providers…), and anything you leave out isn't installed.
- **Choose the AI model:** from a list in **Settings → AI**, or say “Hey Mini, use deepseek pro” or “which AI are you using?”
- **News you can talk about:** “Hey Mini, what's the latest news”, then “tell me more about the second one”. It uses RSS feeds you pick.
- **Memory you control:** “remember that I like short answers”. Mini uses it in its answers, and you can see and edit it in **Settings → Memory**.
- **Conversations without repeating yourself:** ask a follow-up question after an answer with no wake word, say “close it” for the app you just used, and interrupt Mini with “stop”.

See the [changelog](CHANGELOG.md) for everything.

## Quickstart

### Install with Homebrew

On an Apple Silicon Mac, add the Mini tap, trust the Mini formula, and install it:

```bash
brew tap nathanaeldousa/mini
brew trust --formula nathanaeldousa/mini/mini
brew install mini
```
```bash
mini-setup
```

`brew trust` is needed once because the tap isn't part of Homebrew itself. `mini-setup` asks which
features you want, the same as `./install.sh`, then puts Mini.app in `~/Applications`, makes it start at
login (`--no-autostart` to skip that, `--terminal` for no app) and opens the dashboard. Allow the
microphone for **Mini** when macOS asks, follow **Set up Mini** in the dashboard, then try
**“Hey Mini, what time is it?”** Run `mini-setup` again after `brew upgrade mini`.

Your settings, memory, reminders and models live in
`~/Library/Application Support/Mini`, so `brew upgrade mini` keeps them. Coming from a git checkout?
`mini-setup --from ~/Mini` copies your settings over and leaves the checkout as it is.

### Install manually

You need an Apple Silicon Mac (M1 or newer) and about 10 minutes. No coding: you copy a few lines
into Terminal.

1. **Open Terminal**: press ⌘ Space, type `Terminal`, press Return.
2. **Install Apple's command line tools** (Git, and what the menu bar app and helpers are built with).
   Paste this, press Return, and click *Install* in the window that opens:
   ```bash
   xcode-select --install
   ```
3. **Install Python 3.11 or newer** from [python.org/downloads](https://www.python.org/downloads/macos/)
   (or, with [Homebrew](https://brew.sh/): `brew install python`).
4. **Download and set up Mini.** Paste these one at a time:
   ```bash
   git clone https://github.com/NathanaelDousa/Mini.git ~/Mini
   ```
   ```bash
   cd ~/Mini && ./install.sh
   ```
   This downloads the speech model (~40 MB) and the Kokoro voice (~115 MB), asking before each
   download. Choose the features you want when asked (or upfront:
   `./install.sh --features reminders,weather,maps,news`; the rest are off, and nothing is asked).
5. **It starts by itself.** The installer puts Mini.app in `~/Applications`, makes it start at login
   (`--no-autostart` to skip that) and opens the dashboard. Allow the microphone for **Mini** when
   macOS asks, then follow **Set up Mini** in the dashboard: microphone and automation permissions,
   claps, the wake word and the voice. Then say **“Hey Mini, what time is it?”** Clap twice to wake
   the display. **Settings → Health** shows anything still missing, with a button to the right
   System Settings page.

To remove Mini: `mini-uninstall` (Homebrew) or `./uninstall.sh` (it asks before deleting your data and API keys).

Prefer the terminal? `./install.sh --terminal`, then `./run.sh` (Ctrl+C stops it). To start Mini at
login, or not: `./autostart.sh on` / `./autostart.sh off`. To get the newest version later:

```bash
./run.sh --update
```

To try a command from the terminal with macOS actions simulated:

```bash
./run.sh --dry-run --do "what time is it"
```

### Menu bar and web panel

Mini.app (`~/Applications/Mini.app`) runs Mini: it starts Mini in the background, restarts it if it
stops, and stops it when you choose **Quit Mini**. If Mini already runs in a terminal, the app uses that
one. The icon shows listening status and gives you quick access to microphone pause, modes, reminders,
and typed commands. Its log is `mini.log` in your Mini folder (Homebrew: `~/Library/Application Support/Mini`).

Open the [local web panel](http://127.0.0.1:8765) while Mini is running. The panel works with either installation option. Use it to run commands, manage modes and reminders, see recent activity, and change settings. To rebuild the app, run `./ui/build.sh` (it's only rebuilt when it changed, so macOS keeps its permissions).

## Demo

![Mini listens for “Hey Mini, edit mode”, replies “Editing suite online”, and shows the mode’s two configured apps, Premiere Pro and Photoshop.](assets/mini-edit-mode-demo.gif)

The demo uses synthesized speech and simulates app launches.

## Voice commands

Prefix these examples with **“Hey Mini”**. For typed commands, enter the phrase on its own.

| Say | What happens |
| --- | --- |
| “Open Premiere Pro” or “close Photoshop” | Opens or quits an installed app. App names support fuzzy matching and aliases. |
| “Edit mode” or “work mode” | Opens a configured group of apps, with optional display placement and Apple Shortcuts. |
| “Remind me in twenty minutes to check the export” | Saves a reminder that survives restarts and plays a sound, shows a notification, and speaks when due. |
| “Set a timer for ten minutes” or “what are my reminders?” | Starts a timer or lists upcoming reminders. Say “clear my reminders” to remove them. |
| “New project retro mac” | Creates `~/Movies/Projects/Retro Mac/` with media and export folders. If a template is configured, Mini copies and opens it. |
| “Save” or “click file > new window” | Selects a menu item in the frontmost app. Requires Accessibility permission. |
| “Run add artwork” | Runs a shortcut named **Add Artwork** from your Shortcuts library. |
| “Next song” or “what’s playing?” | Controls Spotify or tells you what’s playing. |
| “How much space is left?” | Reports free disk space. Mini can also announce when space drops below the configured threshold. |
| “How’s the traffic to work?”, “where’s the nearest supermarket?”, or “will it rain tomorrow?” | Looks up traffic, nearby places, or the forecast after you set your locations under **Settings → Places**. |
| “Mute”, “lock”, or “go to sleep” | Adjusts audio, locks the screen, or turns off the display. |
| “Goodnight” or “shut down” | Runs the Goodnight routine. The defaults quit apps outside the keep-open list, mute audio, and turn off the display. |

Mini also announces new renders once their file size stays stable for the configured interval. The default watch pattern is `~/Movies/Projects/*/exports`. You can add repeating announcements and commands with `[[schedule]]`.

## Configuration

The panel’s **Settings** and **Modes** tabs save overrides to `config.local.toml` and restart Mini. You can also create that file in the repo root, add just the settings you want to override, and restart manually. [config.toml](config.toml) documents the defaults and available options.

| To change | Where to look |
| --- | --- |
| Wake phrase or microphone | `[wake].phrase` and `[listen].device`. Run `./run.sh --mics` to list input devices. |
| Double or triple clap | `[clap].double` and `[clap].triple`. Use `"wake"`, `"listen"`, a command like `"work mode"`, or `""` to disable the pattern. Triple clap is off by default. |
| Welcome greeting | `[assistant].greeting` and `[welcome].idle_minutes`. By default, double-clapping after 30 minutes without a voice or clap trigger wakes the display and plays the greeting. |
| What stays open at night | `[goodnight].keep_open`. If you assign Goodnight to a clap pattern, double-clap during the countdown to cancel. |
| App names and display placement | Add sound-alike names under `[aliases]`. Assign screens in **Modes** or with `screens` in a command. Screen 1 is the main display. Window placement requires Accessibility permission. |
| Voice and sounds | `[assistant].tts` selects Piper, Kokoro, or the macOS voice. Install Kokoro with `./install.sh --kokoro`. To skip downloading Piper on a fresh install, use `./install.sh --no-piper`. Change alert sounds under `[reminders]` and `[goodnight]`. |
| Apple Reminders | Set `[reminders].also_apple_reminders` to `true` to also add reminders to Apple’s Reminders app. Approve access when macOS asks. |
| Features and integrations | Use `[features]` to toggle features, `[places]` for addresses, and `[exports]` for watched render folders. |

For example, add this mode to `config.local.toml`, restart, and say **“Hey Mini, writing mode.”**

```toml
[commands.writing]
phrases = ["start writing"]
say = "Writing mode is ready."
open = ["TextEdit", "Finder"]
```

Modes can also run Apple Shortcuts with `shortcuts` or a trusted shell command with `run`. Shell commands run as your macOS user and are configured in TOML.

### Privacy and optional AI

- **On-device audio and commands.** Vosk recognizes speech locally. Piper, Kokoro, and the macOS voice provide local speech output. The menu bar and panel can pause listening and release the microphone.
- **Maps and weather.** Apple Maps receives the relevant addresses, searches, or text typed into its address suggestions. Weather uses Apple Maps to locate your home address and sends rounded coordinates to Open-Meteo. Keep addresses in `config.local.toml`.
- **Optional AI.** Set `ai = true` under `[features]` to enable it. By default, AI handles questions and requests the built-in commands don’t recognize. If you use Claude, OpenAI, or DeepSeek, the provider receives recognized text and relevant context. Microphone audio stays on your Mac.

For local AI, install and start Ollama, run `ollama pull llama3.2:3b`, and set `providers = ["ollama"]` under `[ai]`. For a hosted provider, save a key to the macOS Keychain in **Settings** or run `./run.sh --set-key openai` (also accepts `claude` and `deepseek`). Claude also needs `./install.sh --claude`.

Try **“Hey Mini, ask how many frames are in three seconds at 24 fps.”** Say **“Hey Mini, let’s talk”** for follow-up questions without repeating the wake phrase. Say **“thanks”** to end the conversation.

## Automation

Send a one-off command from a shell script, Stream Deck, or Apple Shortcuts:

```bash
./run.sh --do "work mode"
```

For Stream Deck, put the command in a `.command` file using the absolute path to `run.sh`. Make the file executable with `chmod +x` and point a **System → Open** action at it.

While Mini is running, you can also send JSON directly to its HTTP endpoint:

```bash
curl -X POST http://127.0.0.1:8765/do \
  -H "Content-Type: application/json" \
  -d '{"text":"what time is it"}'
```

The server listens on localhost by default. For access from a trusted private network such as Tailscale, configure `[http].host` and `[http].token` and send the token in the `X-Mini-Token` header. Set `http = false` under `[features]` to turn off the HTTP server and panel.

Run `./autostart.sh on` to start Mini at login (Mini.app as a login item), and `./autostart.sh off` to stop that. Check `mini.log` for startup output.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The microphone doesn’t respond | Check **System Settings → Privacy & Security → Microphone** (allow **Mini**, or Terminal if you start it there). Run `./run.sh --mics` and select your input under **Settings** or `[listen].device`. |
| Claps are missed or ordinary sounds trigger them | Run `./run.sh --calibrate`, then clap, talk, and type. For missed claps, try lowering `threshold` or `min_sharpness`. For false triggers, try raising them or lowering `max_clap_length`. |
| The display doesn’t wake | Mini needs the Mac itself to be awake to hear a clap. Listening mode keeps the Mac awake through idle periods while allowing the display to sleep. |
| An app name is misheard | Run `./run.sh --apps` to see which apps Mini found, then add a spoken alias such as `"whats app" = "WhatsApp"` under `[aliases]`. Restart to pick up newly installed apps. |
| You want to try commands without a microphone | Run `./run.sh --type`. For a single command with macOS actions simulated, add `--dry-run` to `--do`. |

## Contributing

Issues and pull requests are welcome. After running the installer, run the checks from the repository root:

```bash
./.venv/bin/python tests/test_all.py
./.venv/bin/python tests/test_voice.py
```

The first suite runs without a microphone or macOS hardware. The voice suite uses macOS speech synthesis, a simulated microphone, and the installed Vosk model to exercise the listening loop.

- [Assistant and CLI](mini/main.py) dispatch commands and run background checks.
- [Voice recognition](mini/voice.py), [clap detection](mini/clap.py), and the [command parser](mini/commands.py) turn audio and text into actions.
- [macOS actions](mini/actions.py) and [Swift helpers](ui/) handle apps, windows, menus, and Maps.
- The [HTTP server](mini/server.py) serves the [web panel](mini/panel.html) and connects it to the assistant.
- [Skills](mini/skills/) are one folder per feature (weather, music, reminders…), each with a `module.toml`. To add one, see [CONTRIBUTING.md](CONTRIBUTING.md#write-a-skill).

## License

[MIT](LICENSE).
