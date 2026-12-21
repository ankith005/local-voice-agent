# Changelog

All notable changes, newest first. Versions follow [semantic versioning](https://semver.org):
MAJOR.MINOR.PATCH. While the version starts with 0, anything may still change.

## v0.2.0 – Voice and the desktop app (2026-12-21)

Jarvis can now hear you, talk back, and lives on your desktop.

### New
- **The desktop app.** A small glowing Jarvis orb floats above your windows. Click him for a chat
  window, drag him anywhere, right-click for Sleep/Wake, Start when I sign in, Show log
  and Quit. A ring around him shows whether he's listening, thinking, speaking or asleep.
- **Voice.** Say "Hey Jarvis", then a command. He answers out loud, and with the chat
  closed, what you said and his reply appear as speech bubbles above him. His questions
  ("May I look inside…?", "Which folder?") are spoken, and you answer by voice, or with
  buttons in the chat window.
- **One-click install.** `Install Jarvis.cmd` sets up everything: Python, Ollama, the AI
  model, the voice files and the shortcuts. `Uninstall Jarvis.cmd` removes him again.
- **Sleep.** "Go to sleep" turns the microphone off completely until you choose Wake.
- **Close apps and games:** "close endless space 2", "quit spotify". He asks first, then
  closes the window the gentle way, like clicking its X.
- **Meet Jarvis.** Ask "who are you?". Rename him anytime: "call yourself Max".
- **Voice tools** for tuning: `python -m agent.voice check` tests the microphone, speech,
  wake word and speech recognition, and `check wake` suggests a sensitivity for your voice.

- **Stop anything:** "leave it", "cancel" or "never mind" ends the whole task, at any step.
- **Folders by voice:** "the 7th one", names heard a bit wrong ("loadcamp" for loadkom),
  chains ("android, then loadkom, then web app"), and "open X" inside the folder you're in.
- **Smoother and nicer app:** cached drawing at 60 fps, no blur effects, a chat window with
  status, "thinking" dots, suggestions, and clickable answers for spoken questions too.

- **Meet Jarvis:** the assistant is now called Jarvis (matching the "Hey Jarvis" wake word),
  drawn as a glowing orb with turning rings that speed up when you hover.
- **Follow-ups:** after a spoken command he asks "Anything else?" and keeps listening;
  "the same folder" means the one you just used.
- **Lighter:** hides during full-screen videos and games, fewer frames when idle, and the
  model leaves the graphics card after 5 idle minutes (`use_gpu: false` keeps it off).

- **Every window counts:** two VS Code windows or several terminals are separate choices, with
  "All of them"; "close the terminals you opened" closes them with what runs in them.
- **VS Code already open?** He asks: a new window, add to the current one, or replace.
- **Hears better:** speech recognition weighs a few readings and knows your app and folder names;
  saying "Hey Jarvis" twice, when the first is only almost heard, wakes him.

- **Knows what day it is** (and says the time); knows who built him and what he runs on.
- **"Stop the timer"**, and "go to sleep" understood inside longer sentences.

- **One tab per site:** searching YouTube or Amazon again reuses the tab already showing it.

### Fixed along the way
- Replies are spoken in full; only long lists are shortened. Emojis aren't read aloud.
- Permission questions are asked in the same way as everything else (voice or chat).

## v0.1.0 – Text agent (2026-12-21)

The first working version: type a command, and it happens on your PC. Everything
runs locally with `qwen3.5:4b` through Ollama.

### What it can do
- **Start your setups:** say `start work` the first time and it sets one up with you
  (project folders, how each starts, VS Code, GitHub page / git status, extra sites),
  then runs it every time after. Any name works: `set up study`.
- **Open apps, games and sites.** Unknown ones are found in your Start menu and Desktop
  shortcuts, or it asks where they are (a path, a folder, a spoken folder, a link) and
  remembers them. `add game <name>` adds one directly.
- **Folders:** `open android folder` finds it and lets you open it in File Explorer,
  look through it step by step (down to a file), or open it in VS Code.
  `list P:`, `open webApp in that`, `run this`, `open a terminal here`.
- **Weather and web search,** after you approve the exact query, answered in a sentence.
- **Timers** and a simple **notes search** (`teach/` folder).

### Guardrails
- Only acts on apps, games, sites and setups you've approved (allowlist).
- Only reads inside folders you've allowed (`permissions.local.yaml`).
- Asks "Did you mean…?" when the model picks something you didn't say.
- Goes online only for web search or weather, after you approve the exact query.
- Logs every action (`logs/actions.jsonl`); `--dry-run` shows actions without doing them.

### For developers
- Model chosen by benchmark (`bench/`), see `docs/decisions/001-model.md`.
- 112 tests, run by CI on Linux and Windows for every pull request.

## v0.0.1 – Phase 0 (2026-12-21)
- Repository, model benchmark, choice of `qwen3.5:4b`.
