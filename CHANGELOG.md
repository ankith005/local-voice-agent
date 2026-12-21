# Changelog

All notable changes, newest first. Versions follow [semantic versioning](https://semver.org):
MAJOR.MINOR.PATCH. While the version starts with 0, anything may still change.

## Unreleased – Voice (phase 2)
- `python -m agent.voice`: download the voice files and check mic, speech, wake word and
  speech recognition; `try-voices` to pick a voice; `check wake` recommends a threshold.
- `python -m agent --voice` (or `--ptt`): wake word → command → spoken answer. Questions,
  permission requests and lists are spoken and answered by voice.
- The assistant has a name, Shiro, and can be renamed.
- `python -m agent.tray`: runs in the background with a tray icon (state colours, Sleep /
  Wake, Show log, Quit); `--install-startup` starts it at sign-in. "Go to sleep" closes the
  microphone until Wake; only one copy runs; it waits for Ollama after sign-in.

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
