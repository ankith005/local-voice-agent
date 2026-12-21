# Local Voice Agent

A voice assistant that runs entirely on my laptop. Say the wake word, say what you
want, and it acts: starts my work setup, launches a game, opens apps and sites, and
answers questions from my own notes. It works offline. When it thinks it needs the
internet, it says exactly what it wants to search and waits for my "yes".

## Goals

- **Local first.** Model, speech recognition and speech output all run on this machine.
- **Asks before going online.** The only network access is a web-search tool that
  shows the query and needs approval. This is enforced in code, not left to the model.
- **Learns my data.** A "teach" folder of notes is indexed locally every day, so it
  can answer from them. Rules (what it may do, which folders) live in a file I control.
- **Light.** The smallest model that is still reliable for my commands, so the laptop
  stays usable while it runs.

## Hardware it's built for

Acer Aspire 7 · NVIDIA RTX 4050 Laptop (**6 GB VRAM**) · 16 GB RAM · Windows 11.
Rule of thumb: the model must fit in the 6 GB of VRAM. Anything that spills into
"shared GPU memory" (normal RAM) gets several times slower.

## How it fits together

```
mic → wake word (openWakeWord) → speech-to-text (faster-whisper, CPU)
    → fast path: known commands ("start work") run instantly, no LLM
    → otherwise: local LLM via Ollama picks a tool or answers
    → tools: run launcher mode · launch game · open app/site · search notes
             · web search (asks first) · timers
    → speech output (Piper, CPU)
```

## Status

See [docs/ROADMAP.md](docs/ROADMAP.md). Current phase: **0 – pick the model.**

## Quick start (Windows, phase 0)

```powershell
# from the repo folder, in PowerShell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # installs Ollama + Python deps, pulls candidate models
.venv\Scripts\python bench\run_bench.py                       # tests each model on my real commands
```

The benchmark prints a table (accuracy, speed, VRAM) and saves a report in
`bench/results/`. Pick the lightest model that passes, set it as `model:` in
`config.yaml`, and note the decision in `docs/decisions/`.

## Repo layout

```
config.yaml          which model, which candidates, wake word, limits
agent/tools.py       the tools the model can call (the same list the agent will use)
bench/               model benchmark: commands.yaml, scoring, runner, results/
scripts/             Windows setup and model download
docs/                roadmap and decisions
tests/               unit tests (python -m pytest)
```
