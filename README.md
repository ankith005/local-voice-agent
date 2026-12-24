# Jarvis: a voice assistant that lives on your PC

https://github.com/user-attachments/assets/1f35a454-b342-4039-9549-8303b789eae4

[![Latest release](https://img.shields.io/github/v/release/ankith005/local-voice-agent?label=download)](https://github.com/ankith005/local-voice-agent/releases/latest)
[![Tests](https://github.com/ankith005/local-voice-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ankith005/local-voice-agent/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Jarvis is a small assistant that floats on your Windows desktop. Say **"Hey Jarvis"**, tell
him what you want, and he does it: opens your projects, apps, games, sites and folders, closes
windows and browser tabs, runs your own **routines**, sets timers, and answers questions. He
runs **entirely on your own computer**: the AI model, the speech recognition and his voice.
He only goes online after showing you the exact search and getting your "yes".

Ask him "who are you?". (Hint: no flying suit.)

**New in 1.0:** routines you build on a canvas (or by voice) and start by saying their name,
your Daily Launcher modes brought in as routines, folders and terminals opening as tabs, and
Jarvis's icon everywhere (taskbar, shortcuts, Settings → Apps). See the [changelog](CHANGELOG.md).

## Download and install (Windows 10/11)

1. Go to **[Releases](https://github.com/ankith005/local-voice-agent/releases/latest)**
   and download **`Jarvis-vX.Y.Z-windows.zip`**.
2. Extract it somewhere it can stay, for example `C:\Users\<you>\Apps`. Jarvis runs from
   there, so don't leave it in Downloads. Avoid a folder that **OneDrive** syncs (Documents or
   Desktop often are): it would upload 6 GB and can lock files. The setup window warns you.
3. Open the **`Jarvis`** folder and double-click **`Install Jarvis.cmd`**.

That's it. A setup window opens, in three pages:

- **Welcome**: where Jarvis installs, the download size, your free disk space, and two choices
  (a Desktop shortcut, start when you sign in). Nothing starts until you press **Install**.
- **Installing**: each step on the left fills in as it finishes, a progress bar shows how far
  the big downloads have got, and cards explain what's happening (and why it takes a while).
- **Finished**: how long it took, and **Start Jarvis now**.

The first install takes a while, because it downloads about 6 GB:

| Step | What | Size |
|---|---|---|
| 1 | Python 3.12 (if you don't have it) | ~30 MB |
| 2 | The Python packages Jarvis uses | ~700 MB |
| 3 | [Ollama](https://ollama.com), which runs the AI model (if you don't have it) | ~2 GB |
| 4 | The AI model (`qwen3.5:4b`) | ~3 GB |
| 5 | The voice files: wake word, speech recognition, Jarvis's voice | ~600 MB |
| 6 | Shortcuts with the Jarvis icon: Start menu, Desktop, start when you sign in, and **Jarvis** / **Repair Jarvis** / **Uninstall Jarvis** in his folder (`Install Jarvis.cmd` is then hidden; Repair Jarvis does the same); the folder gets his icon; he's listed in **Settings → Apps** | |

When it's done, press **Start Jarvis**: he appears as a glowing orb at the bottom right of your
screen. Prefer a plain console? Run `Install Jarvis.cmd /console`. Nothing needs
administrator rights; everything installs for your user only. A log of the install is
kept in `logs\install.log`.

> **"Open File – Security Warning" or "Windows protected your PC"?** Windows shows these for
> downloaded scripts that aren't signed yet. Click **Run** (or **More info → Run anyway**). The
> installer is plain text: open `scripts\install.ps1` in Notepad to read exactly what it does.

> **Why don't `Install Jarvis.cmd` and `Uninstall Jarvis.cmd` have the orb icon?** Windows
> doesn't let `.cmd` files have their own icon. After installing, use the **Jarvis** and
> **Uninstall Jarvis** shortcuts next to them, which do.

**What you need:** Windows 10 or 11 (64-bit), about **10 GB** of free disk space, **8 GB RAM**
(16 GB recommended), and a microphone for voice (or just type). Internet is needed to install. An NVIDIA graphics card with 6 GB or more is recommended (Jarvis was built on an
RTX 4050 laptop with 16 GB RAM). Without one he still works, just slower.

## Using Jarvis

**On your desktop**
- **Click** the orb to open the chat window and type to him. When he has a question,
  you get **Yes/No buttons** or a **list to click**, even when he asked it out loud, and
  always a **Cancel** link. You can also type or paste an answer (handy for links).
- **Drag** him anywhere. He remembers where you left him.
- **Talk:** say **"Hey Jarvis"**, wait for the beep, then your command. With the chat
  closed, what you said and his answer pop up as speech bubbles above him. After he's done
  something he asks "Anything else?" and listens again, no wake word needed; after he's asked
  you something, he just waits for your answer. Say "that's it" or nothing to end.
- **Right-click** him for: Open chat, 🧩 Routines, Test microphone, Sleep/Wake, Start when I
  sign in, Show log, Quit.

**His ring shows what he's doing**

| Ring | Meaning |
|---|---|
| green, breathing | listening for "Hey Jarvis" |
| blue, spinning | thinking |
| purple, pulsing | speaking |
| grey, with z's | asleep: the microphone is **off** |
| orange | waiting for Ollama to start |
| red | something went wrong: right-click → Show log |

**Things to say**

| Say | He… |
|---|---|
| "what can you do?" | tells you, with examples |
| "open brave", "open whatsapp", "play endless space 2" | opens it; if he doesn't know it yet, he finds it (Start menu, Store apps too) or asks where it is (a path, a link or a website like `www.primevideo.com`), and remembers |
| "open YouTube", "open primevideo.com", "open steam://rungameid/730" | opens the site or link, in the tab already showing it if there is one |
| "search songs on YouTube", "search Amazon for bedsheets", "open Google and search for…" | opens that site's search results (YouTube, Google, GitHub, Wikipedia, Spotify, Amazon) |
| "play kesariya on YouTube" | asks, then finds the top YouTube result and plays it |
| "close the YouTube tabs in Chrome", "close the tabs related to Amazon", "close all tabs except Amazon" | goes through the browser's tabs and closes the matching ones (checks each title first) |
| "close vs code", "close all the file explorers", "close the terminals you opened" | lists every matching window (with "All of them"), asks once, closes |
| "close endless space 2", "quit spotify" | finds the open window and, after you say yes, closes it like clicking its X |
| "open the P drive", "open android folder" | finds it and offers File Explorer, VS Code, or looking inside it step by step |
| "open P:\Notes\plan.docx", "open ~/Downloads" | opens that file or folder (programs ask first; a missing file: he asks where it is) |
| "open the P drive, create a folder called tests" | two commands joined by a comma or "and" are done one after the other |
| "create a test folder here", "delete the test folder" | creates it, or moves it to the Recycle Bin after asking (only in folders you allowed) |
| "go back", "go back to loadkom folder" | moves up, or to that folder |
| "open the same folder in VS Code", "open it in a terminal" | opens the folder you just used there |
| "run this" / "open a terminal here" | runs the project you're in, or opens a terminal there |
| "open a terminal in P:\app", "run npm start in P:\app" | a terminal in that folder (a command asks first) |
| "empty the recycle bin" | asks, then empties it |
| "what's the weather in Bengaluru?", "what's the latest cricket news?" | asks before going online, then answers |
| "what's the time?", "set a timer for five minutes", "cancel the timer" | the time and date, timers |
| "add an app", "add an app and name it work teams", "remove app work teams" | asks what's missing; saves or forgets it |
| "call me Ankith", "what's my name?" | remembers your name |
| "clear my history" | deletes what you said and what he did from his logs (asks first) |
| "what are your rules?" | his safety rules (and "turn them off" gets a no) |
| "call yourself Max", "go back to Jarvis" | renames him |
| "start routine", "morning" | see [Routines](#routines) |
| "leave it", "cancel", "never mind", "don't search, leave it" | stops what he's doing, even halfway through his questions |
| after any spoken command | he asks "Anything else?" and keeps listening, no "Hey Jarvis" needed; "no", "that's it" or silence ends it |
| "go to sleep" | turns the microphone off until you choose Wake |
| "goodbye" | closes him |

**Tabs, not windows:** a folder opens as a new tab in the File Explorer window you have open
(Windows 11), and terminals open as tabs in Windows Terminal when it's installed. Browsers reuse
the tab already showing a site.

**Guardrails:** every action passes a set of safety rules that can't be switched off: no
dangerous commands (wiping drives, bulk deletes, registry, shutdown…), no touching Windows,
Program Files, your user folder itself or Jarvis's own files, no acting on links or commands that
only came from a web page, limits per request, and no opening script files malware uses. Settings
can only make them stricter, and everything he does goes into a tamper-evident audit log. Ask
"what are your rules?", or see [SECURITY.md](SECURITY.md).

**Risky actions need you:** deleting, emptying the Recycle Bin, running a program or a command
never accept a spoken "yes" (anyone in the room could say it): you click to confirm on screen, or
say your PIN. Logs hide passwords and keys, are kept 14 days, and "clear my history" deletes them.

**Permissions:** Jarvis only reads folders you allow. Before he looks inside one, he asks,
for example *"May I look inside P:\Projects\app? (to see how it starts) Nothing leaves
this PC."* Your answers are kept in `permissions.local.yaml`, which you can read and edit.

## Routines

A routine is a list of things you'd normally say to Jarvis, saved under a name. **Say the
name** ("morning", or "start my morning routine") and he does the steps in order.

### Making one by voice

| Say | He… |
|---|---|
| "create a routine called morning" | asks for the steps one at a time; say "done" to save |
| "create a routine called study: open VS Code, then open YouTube, then set a timer for 25 minutes" | saves all the steps in one go (split at commas and "then") |
| "add open Spotify to my morning routine" | adds a step at the end |
| "what's in my morning routine?", "list my routines", "delete the morning routine" | reads, lists, or deletes (after asking) |
| "import my daily launcher" | brings in your [Daily Launcher](docs/daily-launcher.md) modes as routines |

### The routine window

Say **"start routine"** or **"edit my morning routine"**, or right-click → **🧩 Routines**.
Each routine is a set of cards on a canvas, joined by arrows: Start → Step 1 → Step 2 → … → End.

- **Click a step** to see and edit all of it in a small popup (long steps are shortened with "…").
  Type it the way you'd say it ("open YouTube"). Under each step Jarvis says what he understood
  ("→ Open youtube."), and 💡 tells you what he'll need, e.g. *"I don't know 'zoomy' yet: I'll
  look for it, or ask where it is."*
- **Every step has ✓ If it works** (go on, stop, or go to step N) **and ✗ If it fails** (ask me,
  go on, stop, or go to step N). Jumps are drawn as labelled arrows ("✗ fails → step 5").
- **Move cards anywhere:** drag a card by ⠿ or any empty part of it; the arrows follow. Save to
  keep it there. **⟲ Tidy** puts the cards back in rows that fit the window.
- **⧉** duplicates a step (change the copy), **(+)** on an arrow inserts a step there, **⋯** makes a
  step earlier or later, inserts or deletes. Jumps keep pointing at the same steps.
- **Zoom and move around:** Ctrl + mouse wheel, or − / + / ⤢ Fit / 100% at the bottom right. The
  wheel scrolls (Shift + wheel sideways), and dragging the empty canvas pans.
- **Save** (Ctrl+S), then **▶ Run**. While a routine runs, from the window or by voice, its steps
  light up: blue running, green done, red failed.
- **⇩ From Daily Launcher** brings in your Daily Launcher modes.

### What a step can be

Any command from the table above, plus:
- `wait 10 seconds` (or minutes): a pause between steps;
- links and paths: `open https://teams.live.com/v2/`, `open steam://rungameid/730`,
  `open P:\Notes\plan.docx`, `open ~/Downloads`;
- folders and projects: `open P:\app`, `open P:\app in vs code`, `open a terminal in P:\app`,
  `run npm start in P:\app`.

### While a routine runs

- **It doesn't ask questions:** it does what the steps say. Folders just open, VS Code opens each
  folder in a new window, and "are you sure?" counts as yes. Only emptying the Recycle Bin, which
  can't be undone, still asks.
- **If a step fails and it's set to "ask me"** (the default), he asks: *"Step 2, 'open my notes',
  didn't work. What should I do instead?"* Say another command, "skip" or "stop". If your command
  works, he offers to keep it in the routine, so next time it just works.
- **"Leave it"** stops the rest of the routine. One step going wrong only fails that step.

Routines are saved in `added.local.yaml`, so you can also edit them there by hand.

## Your settings

Jarvis reads `config.yaml`, then your own **`config.local.yaml`**, which the installer makes for
you in the Jarvis folder. Your file always wins, and updates and repairs never change it. Open it
with Notepad, add only the lines you want different, save, and restart Jarvis.

> **A small request:** please make your changes in `config.local.yaml` only, not in `config.yaml`
> or the other files in the Jarvis folder. The installer checks those files, and a repair or an
> update would put them back. (Jarvis can't change his own settings either: ask him, and he'll
> tell you where to change it.)

For example:

```yaml
voice:
  voice: en_US-hfc_male-medium   # his voice (hear others: python -m agent.voice try-voices)
  voice_effect: none             # none, robot or "deep robot"
  wake_threshold: 0.35           # how easily "Hey Jarvis" wakes him (default 0.4; lower = easier)
agent:
  explorer_tabs: true            # folders open as a new tab in File Explorer
  terminal_tabs: true            # terminals open as Windows Terminal tabs
```

| Setting | What it does |
|---|---|
| `voice: accent` | your English: `auto` (Windows' region: India means Indian English), `standard` or `indian`. Or just say "I speak Indian English" |
| `voice: follow_up` / `follow_up_seconds` | after a spoken command, listen for "Anything else?" without the wake word, and for how long |
| `agent: explorer_tabs` / `terminal_tabs` | tabs instead of new windows for folders / terminals |
| `agent: vscode_open` | when VS Code is already open: `ask` (default), `new`, `add` or `replace` |
| `agent: vscode_in_routines` | what a routine does with VS Code: `new` (default), `add` or `replace` |
| `agent: routine_window_on_run` | show the routine window (each step lighting up) while a routine runs |
| `agent: daily_launcher` | Daily Launcher's folder, if he doesn't find it by himself |
| `llm: keep_alive` / `use_gpu` | how long the model stays on the graphics card; `false` keeps it off the card |
| `llm: context_tokens` | room for the model's prompt (8192); he grows it if a request doesn't fit |

**Your own wake word:** if you rename him ("call yourself Max"), a matching "Hey Max" takes a
model you train once on Google's free Colab. See [docs/custom-wake-word.md](docs/custom-wake-word.md).

**Headsets:** connect a headset with a microphone (Bluetooth too) while Jarvis runs, and he asks
whether to move to it. Say yes, and you'll hear him arrive in your headset. Take it off, and he
moves back to the laptop's microphone.

**Music playing?** When music comes from the laptop's own speakers, it competes with your voice
at the microphone: say "Hey Jarvis" a little louder, or use a headset. Once he's awake, he hears
the command fine.

**Keeping your PC fast:** Jarvis hides while a full-screen video or game is in front, and
draws fewer frames when idle. The AI model leaves the graphics card after 5 quiet minutes
(`llm: keep_alive: 5m`; the next command then takes a few seconds longer). To keep the graphics
card completely free, set `llm: use_gpu: false` (answers get slower).

Things he learns as you go (apps you added, your name, your routines) are saved in
`added.local.yaml`.

## If something goes wrong

- **"Won't do anything, says my rules were edited":** `agent\guardrails.py` no longer matches the
  release, so Jarvis is in locked mode. Run `Install Jarvis.cmd` again or extract the release over
  the folder.
- **Logs:** right-click → **Show log** opens `logs\jarvis.log`: everything he heard, did and said.
  If the app ever closes by itself, **`logs\crash.log`** says where. A command that goes wrong
  doesn't stop him: he says "Sorry, something went wrong with that one" and keeps listening.
- **He doesn't hear you well:** with Jarvis closed, run these in the `Jarvis` folder:

  ```powershell
  .venv\Scripts\python -m agent.voice check mic    # is the microphone working?
  .venv\Scripts\python -m agent.voice check wake   # say "Hey Jarvis" a few times; suggests a wake_threshold
  .venv\Scripts\python -m agent.voice check stt    # does he understand your commands, and how fast?
  ```
- **After updating, check the files:** `.venv\Scripts\python scripts\check_files.py file-check.json`
  (when the update came with a `file-check.json`).

## Update or uninstall

- **Repair:** use **Repair Jarvis** in his folder. Choose **Repair** to put back only what's
  missing or broken, or **Clean reinstall** to delete the Python packages and voice files and
  install them fresh. Your settings, routines and the AI model are kept either way, unless you
  tick **Also reset my settings and routines** (a copy goes to Documents first).
- **Update:** download the new release, extract it **over** your `Jarvis` folder (your
  `*.local.yaml` settings aren't in the download, so they stay), and run
  `Install Jarvis.cmd` again. It only adds what's new. Updating from 0.x to 1.0 keeps your
  settings, apps and permissions.
- **Uninstall:** use **Uninstall Jarvis** (in his folder, the Start menu, or Settings → Apps →
  Jarvis → Uninstall). An uninstall window shows what gets removed and lets you choose: delete
  the `Jarvis` folder (done right away), keep a copy of your settings and routines in
  Documents, and also delete the AI model. Each step ticks off as it goes. Ollama and Python
  stay installed in case other apps use them; remove them in Settings → Apps. Prefer a plain
  console? Run `Uninstall Jarvis.cmd /console`.

## Privacy

Everything runs on your PC. The only times Jarvis uses the internet:
- **installing** (the packages, Ollama, the model and the voice files);
- a **web search, news or weather** you asked for, after he has shown you the exact query and you
  said yes, and a **YouTube video** you asked him to play.

Your settings, routines, permissions, logs and notes stay in the `Jarvis` folder and are never uploaded.

## How it works

```
"Hey Jarvis" (openWakeWord) → your words to text (faster-whisper, on the CPU)
   → fast path for common commands, or the AI model picks a tool (qwen3.5:4b via Ollama, on the GPU)
   → the tool runs, only from an allowlist → he answers (Piper voice) and shows it on screen
A routine runs each step through that same path, one after the other.
Every action on the PC passes the guardrails first (SECURITY.md).
```

New to AI agents? [How it works](docs/HOW-IT-WORKS.md) explains the parts: the model,
tools, the loop, guardrails, and how voice and the app plug into the same agent.
Plans: [roadmap](docs/ROADMAP.md). Changes: [changelog](CHANGELOG.md).

## For developers

```powershell
git clone https://github.com/ankith005/local-voice-agent
cd local-voice-agent
& ".\Install Jarvis.cmd"                              # same installer as the release
.venv\Scripts\python -m pytest -q                    # the tests
```

Other ways to run him:

```powershell
.venv\Scripts\python  -m agent.app        # the desktop app, with a console (errors show there)
.venv\Scripts\pythonw -m agent.app        # the desktop app (what the shortcuts run)
.venv\Scripts\python  -m agent            # typed commands in a terminal (--dry-run: show, don't do)
.venv\Scripts\python  -m agent --voice    # voice in a terminal (--ptt: press Enter instead of the wake word)
.venv\Scripts\pythonw -m agent.tray       # a tray icon only, no chat window
```

**Choosing a model:** `scripts\setup.ps1` downloads the candidate models and
`bench\run_bench.py` tests each one on the commands in `bench\commands.yaml` (accuracy,
speed, memory, GPU fit), with the same tools the agent gives the model. The lightest one that
passes goes in `config.yaml` as `model:`. Why `qwen3.5:4b`: [docs/decisions/001-model.md](docs/decisions/001-model.md).

**Branches:** work happens on `feature/*` branches with pull requests into `dev`. A release
merges `dev` into `main` and pushes a tag `vX.Y.Z` (matching `__version__` in
`agent/__init__.py` and a `## vX.Y.Z` section in the changelog). GitHub then runs the tests,
builds `Jarvis-vX.Y.Z-windows.zip` (`scripts/build_release.py`) and publishes the release with
notes from the changelog.

```
agent/              the agent: loop (core.py), fast path, tools (tools.py) and actions (actions.py)
agent/routines.py   routines: steps, "if it works / fails", what a step means, the canvas layout
agent/daily_launcher.py   Daily Launcher modes -> routines
agent/guardrails.py the safety rules every action passes (see SECURITY.md), sealed by guardrails.sha256
agent/security.py, privacy.py   PIN, hiding secrets, Ollama check; log retention and "clear my history"
agent/browser_tabs.py, window_tabs.py   reusing and closing browser tabs; Explorer and terminal tabs
agent/voice/        wake word, speech recognition, speech output, the voice loop
agent/app/          the desktop app: brain.py (agent + voice thread), ui.py (orb, bubbles, chat),
                    routine_window.py (the routine canvas), look.py, icon.py
assets/             jarvis.ico, jarvis.png, uninstall.ico
bench/              model benchmark
scripts/            install.ps1 / uninstall.ps1, their windows (setup_window.ps1, uninstall_window.ps1,
                    ui_common.ps1), build_release.py, check_files.py, developer setup
docs/               how it works, roadmap, Daily Launcher, design decisions
tests/              unit tests (python -m pytest)
```

## License

[MIT](LICENSE): free to use, change and share.
