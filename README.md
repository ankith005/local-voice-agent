# Local Voice Agent

An offline voice assistant that runs entirely on your own PC. Say the wake word, say
what you want, and it acts: sets up your work environment, launches a game, opens
apps and sites, and answers questions from your own notes. It works without the
internet. When it thinks it needs the web, it tells you exactly what it wants to
search and waits for your "yes".

> **Status:** early development, built in the open, one phase at a time.
> See the [roadmap](docs/ROADMAP.md). Current phase: **1 – text agent.**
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

Something not listed yet? Just say it ("open obs", "add game minecraft"). The agent
looks in your Start menu and Desktop shortcuts, or asks where it is (you can give a
folder and it finds the program inside), then remembers it in `added.local.yaml`.

Every action is logged in `logs/actions.jsonl`. To start Daily Launcher modes, see
[docs/daily-launcher.md](docs/daily-launcher.md).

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

Your notes (`teach/`), logs and local settings are listed in `.gitignore`, so they
are never committed or pushed. Keep personal data there, not in tracked files.

## License

[MIT](LICENSE): free to use, change and share.
