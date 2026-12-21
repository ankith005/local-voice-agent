# Jarvis: a voice assistant that lives on your PC

[![Latest release](https://img.shields.io/github/v/release/ankith005/local-voice-agent?label=download)](https://github.com/ankith005/local-voice-agent/releases/latest)
[![Tests](https://github.com/ankith005/local-voice-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ankith005/local-voice-agent/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Jarvis is a small assistant that floats on your Windows desktop. Say **"Hey Jarvis"**, tell
him what you want, and he does it: opens your projects, apps, games, sites and folders,
sets timers, and answers questions. He runs **entirely on your own computer**: the AI
model, the speech recognition and his voice. He only goes online after showing you the
exact search and getting your "yes".

Ask him "who are you?". (Hint: no flying suit.)

## Download and install (Windows 10/11)

1. Go to **[Releases](https://github.com/ankith005/local-voice-agent/releases/latest)**
   and download **`Jarvis-vX.Y.Z-windows.zip`**.
2. Extract it somewhere it can stay, for example your **Documents** folder. Jarvis runs
   from there, so don't leave it in Downloads.
3. Open the **`Jarvis`** folder and double-click **`Install Jarvis.cmd`**.

That's it. The installer does everything by itself (it takes a while the first time):

| Step | What | Size |
|---|---|---|
| 1 | Python 3.12 (if you don't have it) | ~30 MB |
| 2 | The Python packages Jarvis uses | ~700 MB |
| 3 | [Ollama](https://ollama.com), which runs the AI model (if you don't have it) | ~1 GB |
| 4 | The AI model (`qwen3.5:4b`) | ~3 GB |
| 5 | The voice files: wake word, speech recognition, Jarvis's voice | ~600 MB |
| 6 | Shortcuts: Start menu, Desktop, and start when you sign in | |

When it's done, Jarvis appears as a glowing orb at the bottom right of your screen. Nothing needs
administrator rights; everything installs for your user only. A log of the install is
kept in `logs\install.log`.

> **"Windows protected your PC"?** Windows shows this for scripts it hasn't seen before.
> Click **More info → Run anyway**. The installer is a plain text script; you can open
> `scripts\install.ps1` in Notepad to read exactly what it does.

**What you need:** Windows 10 or 11, about **10 GB** of free disk space, and a microphone
for voice. An NVIDIA graphics card with 6 GB or more is recommended (Jarvis was built on an
RTX 4050 laptop with 16 GB RAM). Without one he still works, just slower.

## Using Jarvis

**On your desktop**
- **Click** the orb to open the chat window and type to him. When he has a question,
  you get **Yes/No buttons** or a **list to click**, even when he asked it out loud, and
  always a **Cancel** link. You can also type or paste an answer (handy for links).
- **Drag** him anywhere. He remembers where you left him.
- **Talk:** say **"Hey Jarvis"**, wait for the beep, then your command. With the chat
  closed, what you said and his answer pop up as speech bubbles above him.
- **Right-click** him for: Open chat, Sleep/Wake, Start when I sign in, Show log, Quit.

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
| "start work" | the first time, sets up your work with you (project folders, how each one starts, VS Code, extra sites); after that, opens it all |
| "open android folder" | finds it and offers File Explorer, VS Code, or looking inside it step by step |
| "run this" / "open a terminal here" | runs the project you're in, or opens a terminal there |
| "open brave", "open whatsapp", "play endless space 2" | opens it; if he doesn't know it yet, he finds it (Start menu, Store apps too) or asks where it is, and remembers |
| "play kesariya on YouTube", "open YouTube and play…" | asks, then finds the top YouTube result and plays it |
| searching or playing again | uses the browser tab already showing that site (YouTube, Amazon, Google…) instead of opening another |
| "search songs on YouTube", "open Google and search for…" | opens that site's search results (YouTube, Google, GitHub, Wikipedia, Spotify, Amazon) |
| "close vs code", "close all the terminals", "close the terminals you opened" | lists every matching window (with "All of them"), asks once, closes |
| "go back", "go back to loadkom folder" | moves up, or to that folder |
| "close endless space 2", "quit spotify" | finds the open window and, after you say yes, closes it like clicking its X |
| "set a timer for five minutes" | sets a timer |
| "what's the weather in Bengaluru?" | asks before going online, then answers |
| "leave it", "cancel", "never mind" | stops what he's doing, even halfway through his questions |
| "open android folder, then loadkom folder, then web app folder" | follows the folders in that order |
| "add an app", "add an app and name it work teams", "remove app work teams" | asks what's missing; saves or forgets it |
| after any spoken command | he asks "Anything else?" and keeps listening, no "Hey Jarvis" needed; "no", "that's it" or silence ends it |
| "open the same folder in VS Code", "open it in a terminal" | opens the folder you just used there |
| "go to sleep" | turns the microphone off until you choose Wake |
| "call yourself Max" | renames him |
| "goodbye" | closes him |

**Permissions:** Jarvis only reads folders you allow. Before he looks inside one, he asks,
for example *"May I look inside P:\Projects\app? (to see how it starts) Nothing leaves
this PC."* Your answers are kept in `permissions.local.yaml`, which you can read and edit.

## Your settings

Jarvis reads `config.yaml`, then your own **`config.local.yaml`** (copy
`config.local.example.yaml` to start one). Your file always wins, and updates never
overwrite it. For example:

```yaml
voice:
  voice: en_US-hfc_male-medium   # his voice (hear others: python -m agent.voice try-voices)
  voice_effect: none             # none, robot or "deep robot"
  wake_threshold: 0.33           # how easily "Hey Jarvis" wakes him (check wake suggests one)
```

**Your own wake word:** if you rename him ("call yourself Max"), a matching "Hey Max" takes a
model you train once on Google's free Colab. See [docs/custom-wake-word.md](docs/custom-wake-word.md).

**Keeping your PC fast:** Jarvis hides while a full-screen video or game is in front, and
draws fewer frames when idle. The AI model leaves the graphics card after 5 quiet minutes
(`llm: keep_alive: 5m`; the next command then takes a few seconds longer). To keep the graphics
card completely free, set `llm: use_gpu: false` in `config.local.yaml` (answers get slower).

Things he learns as you go (apps you added, your work setups) are saved in
`added.local.yaml`.

**If he doesn't hear you well:** with Jarvis closed, run these in the `Jarvis` folder:

```powershell
.venv\Scripts\python -m agent.voice check mic    # is the microphone working?
.venv\Scripts\python -m agent.voice check wake   # say "Hey Jarvis" a few times; suggests a wake_threshold
.venv\Scripts\python -m agent.voice check stt    # does he understand your commands, and how fast?
```

## Update or uninstall

- **Update:** download the new release, extract it **over** your `Jarvis` folder (your
  `*.local.yaml` settings aren't in the download, so they stay), and run
  `Install Jarvis.cmd` again. It only adds what's new.
- **Uninstall:** double-click **`Uninstall Jarvis.cmd`**. It stops Jarvis, removes his
  shortcuts and offers to delete the AI model. Then delete the `Jarvis` folder. Ollama and
  Python stay installed in case other apps use them; remove them in Settings → Apps.

## Privacy

Everything runs on your PC. The only times Jarvis uses the internet:
- **installing** (the packages, Ollama, the model and the voice files);
- a **web search or weather** you asked for, after he has shown you the exact query and you said yes.

Your settings, permissions, logs and notes stay in the `Jarvis` folder and are never uploaded.

## How it works

```
"Hey Jarvis" (openWakeWord) → your words to text (faster-whisper, on the CPU)
   → fast path for common commands, or the AI model picks a tool (qwen3.5:4b via Ollama, on the GPU)
   → the tool runs, only from an allowlist → he answers (Piper voice) and shows it on screen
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
.venv\Scripts\pythonw -m agent.app        # the desktop app (what the shortcuts run)
.venv\Scripts\python  -m agent            # typed commands in a terminal (--dry-run: show, don't do)
.venv\Scripts\python  -m agent --voice    # voice in a terminal (--ptt: press Enter instead of the wake word)
.venv\Scripts\pythonw -m agent.tray       # a tray icon only, no chat window
```

**Choosing a model:** `scripts\setup.ps1` downloads the candidate models and
`bench\run_bench.py` tests each one on the commands in `bench\commands.yaml` (accuracy,
speed, memory, GPU fit). The lightest one that passes goes in `config.yaml` as `model:`.
Why `qwen3.5:4b`: [docs/decisions/001-model.md](docs/decisions/001-model.md).

**Branches:** work happens on `feature/*` branches with pull requests into `dev`. A release
merges `dev` into `main` and pushes a tag `vX.Y.Z`. GitHub then runs the tests, builds
`Jarvis-vX.Y.Z-windows.zip` (`scripts/build_release.py`) and publishes the release with
notes from the changelog.

```
agent/            the agent: loop (core.py), fast path, tools and actions, typed CLI
agent/voice/      wake word, speech recognition, speech output, the voice loop
agent/app/        the desktop app: brain.py (agent + voice thread), ui.py (Qt windows), look.py
bench/            model benchmark
scripts/          install.ps1, uninstall.ps1, build_release.py, developer setup
docs/             how it works, roadmap, design decisions
tests/            unit tests (python -m pytest)
```

## License

[MIT](LICENSE): free to use, change and share.
