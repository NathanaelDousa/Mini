# Changelog

What's new in Mini, newest first, in plain words. The README's [What's new](README.md#whats-new)
shows the latest few.

## 2026-12-02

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
