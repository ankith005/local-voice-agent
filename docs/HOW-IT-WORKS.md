# How the agent works

Every AI agent, from this one to large commercial ones, has the same four parts.
Here is where each lives in this repo.

## 1. The brain: a language model (`agent/llm.py`)
The model reads text and writes text. It can't click, open or delete anything.
We run `qwen3.5:4b` locally through Ollama (see `docs/decisions/001-model.md`).

## 2. Tools: what the agent can do (`agent/tools.py`, `agent/actions.py`)
A **tool** is a function we wrote, described to the model by a name, a sentence and
its inputs (a "schema"):

```
open_app(app: string): Open an installed desktop application.
```

The model can't run the function. It can only *ask* for it, by replying with a
**tool call** such as `open_app(app="Spotify")`. Our code decides whether to honour
that request and then does the work. This split is what keeps an agent safe.

Two kinds of tool:
- **Action tools** change something (open, launch, start a timer). Their result is a
  short sentence for you.
- **Information tools** fetch something (`search_notes`). Their result goes back to
  the model, which then answers in its own words.

## 3. The loop (`agent/core.py`)
```
your words
  → fast path?  a clear, known command ("open spotify") runs instantly, no model
  → model: sees your words + the tool list → answers, or requests tool calls
  → our code runs each requested tool
  → information tool? → model reads the result and answers
  → reply to you
```
Bigger agents repeat the middle step several times (plan → act → look → act again).
Ours does one round, which is enough for commands and keeps it fast.

## 4. Guardrails: the rules it can't break
- **Permissions: it only reads where you allowed.** Searching a folder, reading a
  project's files, looking at shortcuts: each needs your yes once (saved in
  `permissions.local.yaml`). Refuse a folder and it asks which files it may read.
  Naming a folder lets it *find* the folder; reading inside is asked separately.
  Why bother if it's all local? The model makes mistakes, web search is the one way
  out (you see every query), and downloaded projects can contain harmful scripts.
They're enforced in code, not by asking the model nicely:
- **Allowlist:** tools only act on modes/apps/games/sites listed in your settings.
  Something new is added only with your answer: the agent looks in your Start menu
  and Desktop shortcuts and asks "Add it?", or asks you where it is (a path, a folder
  it searches for the program, a spoken folder like "D drive games minecraft", or a
  link). New entries go to `added.local.yaml`.
- **Asks before going online:** `web_search` and `get_weather` wait for your yes, then
  read the answer and reply. All internet access is in `agent/online.py` and goes
  through `System.fetch`, so it's easy to see (and audit) what goes online.
- **Checks the model's pick:** before opening or launching anything the model chose,
  the agent checks you actually said something like it. If you said "open brave" and
  the model picked "counter strike 2", it asks "Did you mean…?" instead of launching.
- **Fails safely:** unknown tools or bad inputs are refused, not guessed at.
- **Log:** every action is written to `logs/actions.jsonl`.
- **Dry run:** `--dry-run` shows what would happen without doing it.

## 5. Typing, voice and windows: same agent, different doors
The agent's tools never talk to you directly. When they need you, they call one of four
functions: `confirm` (yes/no), `ask` (a few words), `choose` (pick from a list) and
`inform` (a message). Whoever runs the agent plugs in its own versions:

- the typed CLI (`python -m agent`) uses `input()` and `print()`;
- voice (`--voice`) speaks the question and listens for the answer (`agent/voice/loop.py`);
- the app answers with buttons in the chat window, or by voice if you started by voice.

The app splits into two threads. The **brain** (`agent/app/brain.py`) owns the agent,
the microphone and the speaker, and reports what happens as events ("heard", "reply",
"question", "state"). The **window thread** (`agent/app/ui.py`) only draws. Qt widgets
may only be touched from the window thread, so events cross over through a Qt signal.
Because the brain doesn't know about windows, it is tested without any (`tests/test_app_brain.py`).

## Where your data lives
- `config.yaml`: shared defaults (in git).
- `config.local.yaml`: your apps, games, paths (not in git).
- `added.local.yaml`: what the agent added for you, including mode setups (not in git).
- `permissions.local.yaml`: folders and files it may read (not in git).
- `teach/`: your notes (not in git).
- `app.local.yaml`: where you left the floating face (not in git).
- `logs/`: what it did, `jarvis.log` for the app, `install.log` for the installer (not in git).
