# Changelog

What's new in Mini, newest first, in plain words. The README's [What's new](README.md#whats-new)
shows the latest few.

## 2026-12-03

**Talking with the AI**
- A slightly broken reply from the AI no longer ends in "I couldn't reach the AI": Mini reads the answer out of it.
- Faster answers in a conversation: Mini waits a shorter pause before it takes what you said, and after
  an update it no longer rebuilds its speech helper the first time you talk.

**Listening after a command**
- In the few seconds after a command, when Mini listens without "hey mini", talk no longer turns
  into a command: "oh so it's going to be rainy today" opened Spotify (as "open music"). Mini now
  checks that what you said really contains the command, while you talk, so it's no slower.

**Updates**
- `mini-setup` after an upgrade restarts Mini, so the new version runs right away and the dashboard
  opens on it (before, the old one kept running until the next login).

**A faster "hey mini"**
- Just "hey mini" and a pause: Mini answers about half a second sooner (it no longer waits out the
  speech recognizer's full pause; "hey mini, what time is it" in one go works as before).
- The reply plays before Mini looks at the menus of the app in front, not after.
- Mini plays its speech itself instead of starting a player for each sentence: on Bluetooth
  headphones each sentence starts about 0.4 s sooner.

**Mini is an app**
- The installer (and `mini-setup`) puts Mini.app in `~/Applications`, makes it start at login and opens
  the dashboard when it's done. `--no-autostart` skips the login item, `--terminal` skips the app.
- Mini.app runs Mini itself and restarts it if it stops, so macOS asks for the microphone and
  automation for "Mini", not Terminal. It's only rebuilt when it changed, so updates keep those permissions.
- It replaces `brew services` and the old autostart: those entries are removed so Mini doesn't run twice.
- **Set up Mini** in the dashboard is a checklist: microphone and automation permissions (with a test
  and a button to the right System Settings page), claps with a sensitivity pick, the wake word, a
  voice picker with Listen, and your name.

**Listening and the web**
- Music in Spotify or Apple Music fades down while Mini listens and talks, and back up after.
- Said "hey mini" a bit too softly? Saying it again right away now wakes Mini.
- "Open YouTube", "search YouTube for lofi music", "google cheap flights", also after "open the
  browser and…": opens the page in your browser.

**Mini.app**
- Mini.app has the Mini logo as its icon (in Finder, System Settings and Login Items).
- "Check again" in Health sees an Accessibility permission you just turned on, without restarting Mini.

**Looks**
- A new logo, and a little Mini next to the greeting that shows what it's doing: listening, in a
  call, sleeping (mic off), typing mode or offline.
- A question the AI asks after a long talk ("Want to hear them?") is no longer dropped: your
  "yes please" gets an answer.

**Uninstall**
- `mini-uninstall` (Homebrew) or `./uninstall.sh`: stops Mini, removes Mini.app, its login item and its
  permissions, and asks before deleting your data and API keys.

**Coming back**
- When a clap wakes Mini after a while away, it asks how you are ("How's your day going?") instead of
  "All systems nominal", and you can just answer: it talks on with the AI until you're quiet. Without
  the AI it says "Welcome back".

**Kokoro is the default voice**
- The installer downloads it by default. If it's missing or fails, Mini uses Piper, then the macOS voice.

**Modes**
- An app that isn't installed (like Docker) no longer stops you from saving or removing any mode. The
  dashboard marks it "not installed" with a one-click Remove, and the mode opens the rest and says what's missing.
- The example modes only include apps your Mac has.

## 2026-12-02

**Pick your features**
- Every feature is a module: news, maps, reminders, music, the voices (Piper, Kokoro), the AI
  providers (DeepSeek, Claude, ChatGPT, Ollama), menus, shortcuts… The installer asks which ones
  you want, asks before each download, and installs nothing you left out. A feature that's off
  adds nothing: no speech phrases, no panel card, no background work.
- `./install.sh --features news,maps` picks them without asking.
- **Homebrew** support is ready for the first release. See [Install with Homebrew](README.md#install-with-homebrew) for the tap, trust, and install commands.
  Settings and models are kept in `~/Library/Application Support/Mini`, so upgrades don't touch them.

**Choose the AI model**
- From a list of the provider's real models in Settings → AI.
- By voice: "use deepseek pro", "switch to the faster model", "which AI are you using".

**Fixes and speed**
- Questions after "Yes?" are answered about 1.7 s sooner.
- Questions no longer trigger commands: "what is a lock screen" doesn't lock the screen, and
  "how long to boil an egg" isn't a traffic request.
- "What's the latest DeepSeek model" is no longer heard as "what's the latest news".
- The disk warning uses Finder's number and ignores a short dip.
- The menu bar has "Not in a call?" for when an app holds the mic without a call.
- A reminder that fails to ring can't take others with it.
- The installer stops on a failed download instead of saving a broken model.

**Settings you can change in the panel**
- **How easily it wakes up:** easily, normal, or only when "hey mini" is said clearly (noisy room, TV).
- **How loud a clap must be:** soft claps count, normal, or only loud claps.
- **Quiet hours,** like 23:00 to 08:00: reminders, finished exports and warnings arrive as a
  notification only, without speech and without waking the screen.
- **Answer length:** short (one sentence), normal (two) or detailed (up to five).
- How long Mini listens for a follow-up question after it answers, the push-to-talk shortcut,
  and a switch for interrupting Mini by talking.

**News**
- "Hey Mini, what's the latest news", "tech news", "any news about Apple": headlines from RSS
  feeds you pick in Settings → News (free, no account).
- Then ask on without the wake word: "tell me more about the second one".

**Conversations**
- **Memory you control:** "remember that I like short answers", "what do you know about me",
  "forget that…". It's kept on your Mac and editable in Settings → Memory.
- "Close it" and "open that again" mean the app you just used.
- After an answer, ask a follow-up question without "hey mini". When Mini offers something
  ("…if you'd like"), a "yes", "yeah" or "sure" goes back to it.
- Commands are taken about 0.4 s sooner, and Mini waits when you pause mid-sentence ("…and", "um").
- In "let's talk", Apple's on-device recognizer reads what you say, which is more accurate.
- On Bluetooth headphones, the start of Mini's first word is no longer cut off.

## 2026-12-01

**Talking feels smoother**
- Answers are spoken while the AI is still writing them. The first words come about half a
  second sooner.
- **Cut in:** say "stop" or "hey mini" while Mini talks.
- **Push to talk:** hold ⌥M (from the menu bar app), talk and let go. No wake word is needed.
- **Fix what Mini heard:** correct a misheard command in Activity, and Mini remembers the fix.
- The menu bar icon shows when Mini is listening and when it's talking.

**More Mini can do**
- **Conversation mode:** "hey mini, let's talk", for back-and-forth with the AI.
- **Weather,** and several commands at once ("close Photoshop and Spotify").
- **Control inside apps:** run Apple Shortcuts and click menu items ("save", "export media").
- **Undo that:** takes back the last thing Mini did.
- **"What can you do?"** and a Commands page in the panel.
- **Realistic Kokoro voice,** and modes that remember which screen each app opens on.
- **Apple's on-device recognizer** as an option for questions.

**Fewer mistakes**
- Questions are no longer forced into commands, and near-misses are matched ("skip this track").
- Fewer false wakes. The wake word rests during calls (FaceTime, Zoom, Teams, WhatsApp…).

**Setup and the panel**
- Health check and first-run setup in the panel.
- Usage counter for AI tokens and online requests.
- `./run.sh --update`, plus install steps for non-developers.
- Skills: one file per feature.
- Tests run on every push.

## 2026-11-30

**First version**
- Clap and voice assistant: "hey mini, open Photoshop", modes, reminders and timers, Spotify,
  disk space, export alerts and new projects.
- Optional AI (Claude, ChatGPT, DeepSeek, Ollama) for questions.
- Web panel, menu bar app, local HTTP endpoint and `--do` for Stream Deck and scripts.
- Traffic and nearby places via Apple Maps.
