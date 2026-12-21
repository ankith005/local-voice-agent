# Local Voice Agent: meet Shiro

An offline voice assistant called **Shiro** (rename yours anytime: "call yourself Max").
Ask it "who are you?" for the story behind the name.

It runs entirely on your own PC. Say the wake word, say
what you want, and it acts: sets up your work environment, launches a game, opens
apps and sites, and answers questions from your own notes. It works without the
internet. When it thinks it needs the web, it tells you exactly what it wants to
search and waits for your "yes".

> **Status:** early development, built in the open, one phase at a time.
> See the [roadmap](docs/ROADMAP.md) and [changelog](CHANGELOG.md). Latest release: **v0.1.0**
> (typed commands). Next: **phase 2 – voice.**
> New to agents? Start with [How it works](docs/HOW-IT-WORKS.md).

## Goals

- **Local first.** The AI model, speech recognition and speech output all run on your machine.
- **Asks before going online.** The only network access is a web-search tool that
  shows the query and needs your approval. This is enforced in code, not left to the model.
- **Learns your data.** A `teach/` folder of notes is indexed locally, so it can
  answer from them. A rules file you control sets what it may do and which folders it may touch.
- **Light.** It uses the smallest model that is still reliable for your commands, so the
  computer stays usable while it runs.

## Requirements

- Windows 10/11 (other systems later)
- An NVIDIA GPU with **6 GB+ VRAM** is recommended (developed on an RTX 4050 Laptop, 6 GB,
  with 16 GB RAM). Smaller models also run on the CPU, but slower.
- About 10 GB of free disk space for models

Rule of thumb: the model must fit in your GPU's dedicated memory. Anything that spills
into "shared GPU memory" (normal RAM) gets several times slower.

## How it fits together

```
mic → wake word (openWakeWord) → speech-to-text (faster-whisper, CPU)
    → fast path: known commands ("start work") run instantly, no LLM
    → otherwise: local LLM via Ollama picks a tool or answers
    → tools: run launcher mode · launch game · open app/site · search notes
             · web search (asks first) · timers
    → speech output (Piper, CPU)
```

## Quick start (Windows, phase 0)

```powershell
# from the repo folder, in PowerShell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # installs Ollama + Python deps, downloads candidate models
.venv\Scripts\python bench\run_bench.py                       # tests each model on your commands
```

The benchmark prints a table (accuracy, speed, memory, GPU fit) and saves a report in
`bench/results/`. Pick the lightest model that passes and set it as `model:` in
`config.yaml`. Add the phrases you actually say to `bench/commands.yaml` first: the
best model is the one that understands *your* wording.

## Using the agent (phase 1: typed commands)

1. Copy `config.local.example.yaml` to `config.local.yaml` and list your own modes,
   apps, games and sites. The agent only acts on what's listed there.
2. Try it safely first, then for real:

```powershell
.venv\Scripts\python -m agent --dry-run    # shows what it would do
.venv\Scripts\python -m agent              # does it
```

```
you> start work
   ✓ run_mode(mode='Work')
agent> Starting Work mode.
   (fast, 0.00s)
you> whats the weather in bengaluru
   I want to search the web for "weather bengaluru". OK? [y/N]
```

**Your work setup:** say `start work` the first time and the agent sets it up with
you: which project folders (by path, by name, "search P:", or say "browse" to pick
from numbered lists of folders), how each one starts (it reads
`package.json` and similar and suggests `npm run dev`), whether to open VS Code, the
project's GitHub page or `git status`, and any extra sites. Next time, `start work`
opens everything. Any name works: `set up study`, `start streaming`.

**Permissions:** the agent only reads inside folders you allow. Before it searches a
folder, reads a project's files or looks at your shortcuts, it asks, e.g. *"May I
look inside P:\Projects\app? (to see how it starts) Nothing leaves this PC."* Say no
and it asks which files it may read instead. Your answers are kept in
`permissions.local.yaml`, which you can read and edit anytime.

**Folders:** "open android folder" finds it in your allowed folders and asks: open in
File Explorer, look inside it here, or open in VS Code. Looking inside gives numbered
lists you can follow down to the file you want; "open webApp in that" carries on from
where you are. If it can't find something, it offers to look around or search elsewhere.

Something not listed yet? Just say it ("open obs", "add game minecraft"). The agent
looks in your Start menu and Desktop shortcuts, or asks where it is (you can give a
folder and it finds the program inside), then remembers it in `added.local.yaml`.

Every action is logged in `logs/actions.jsonl`. Using Daily Launcher? A mode can also
run its modes, see [docs/daily-launcher.md](docs/daily-launcher.md).

## Voice (phase 2, in progress)

```powershell
.venv\Scripts\python -m pip install -r requirements-voice.txt
.venv\Scripts\python -m agent.voice download    # voice files, once (~600 MB)
.venv\Scripts\python -m agent.voice check       # mic, speak, wake word, speech recognition
```
Each part can be checked alone: `check mic`, `check speak`, `check wake`, `check stt`.
`check wake` also measures your voice and recommends a `wake_threshold`.

Then talk to it:
```powershell
.venv\Scripts\python -m agent --voice          # say "Hey Jarvis", wait for the beep, then a command
.venv\Scripts\python -m agent --voice --ptt    # press Enter instead of the wake word
```
It answers out loud and shows everything on screen. Its questions are spoken too: answer
"yes" / "no", or pick from a list by number or name ("the backend one"). Say "never mind"
to cancel a question, and "goodbye" to stop.

### In the background, from sign-in

```powershell
.venv\Scripts\pythonw -m agent.tray                  # runs with a tray icon, no window
.venv\Scripts\python  -m agent.tray --install-startup # start it when you sign in
.venv\Scripts\python  -m agent.tray --remove-startup  # undo that
```
The tray icon (by the clock) shows what it's doing: green listening, blue thinking or
speaking, grey asleep, orange waiting for Ollama, red stopped by an error. Right-click it
for **Sleep / Wake**, **Show log** (`logs/shiro.log`) and **Quit**. Saying "go to sleep"
closes the microphone completely until you choose Wake; "goodbye" quits.

Settings are under `voice:` in `config.yaml`; put your own in `config.local.yaml`, inside
one `voice:` section (wake word sensitivity, voice, effect, speech model, microphone).

## Repo layout

```
config.yaml          shared settings: model, default sites, limits
config.local.example.yaml   template for your own apps, games, modes (copy to config.local.yaml)
agent/               the agent: loop (core.py), fast path, tools and actions, CLI (__main__.py)
agent/tools.py       the tools the model can call (the same list the benchmark tests)
bench/               model benchmark: commands.yaml, scoring, runner, results/
scripts/             Windows setup and model download
docs/                roadmap and design decisions
tests/               unit tests (python -m pytest)
```

## Privacy

Everything runs on your PC. Your notes (`teach/`), logs, settings, saved setups and
permissions (`*.local.yaml`) are listed in `.gitignore`, so they are never committed
or pushed. The agent only goes online for a web search or weather, after you approve
the exact query.

## License

[MIT](LICENSE): free to use, change and share.
