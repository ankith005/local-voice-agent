"""Bring Daily Launcher's modes into Jarvis as routines.

Daily Launcher (the Node.js app) keeps its modes in config.json, each a list of actions:

    {"label": "Work", "actions": [{"type": "open", "target": "https://claude.ai"},
                                  {"type": "project", "path": "P:/app", "command": "npm start", "editor": true},
                                  {"type": "wait", "seconds": 2}]}

Each action becomes one or more routine steps, written the way you'd say them, so the
routine window can show and edit them like any other step:

    open https://claude.ai / run npm start in P:/app / open P:/app in vs code / wait 2 seconds

Modes with choices ("Games: which game?") become one routine per choice ("Games Counter-Strike 2").
Nothing is changed in Daily Launcher itself.
"""
import json
import re
from pathlib import Path

DEFAULT_PLACES = ["P:/Auto Run/daily-launcher", "P:/Personal project/daily-launcher", "~/daily-launcher",
                  "~/Documents/daily-launcher", "~/Desktop/daily-launcher"]


def find_config(settings, extra=None):
    """config.json of Daily Launcher: from what you said, your settings, a mode that runs
    launcher.js, or the usual places. None if not found."""
    places = [extra] if extra else []
    places.append((settings.get("agent") or {}).get("daily_launcher"))
    for value in (settings.get("modes") or {}).values():          # Work: node "P:\...\launcher.js" --mode Work
        m = re.search(r"""["']?([^"']*?launcher\.js)""", str(value))
        if m:
            places.append(str(Path(m.group(1)).parent))
    places += DEFAULT_PLACES
    for place in places:
        if not place:
            continue
        path = Path(str(place).strip().strip("\"'")).expanduser()
        if path.is_file() and path.suffix.lower() == ".json":
            return path
        if (path / "config.json").is_file():
            return path / "config.json"
        if path.is_file() and path.name == "launcher.js" and (path.parent / "config.json").is_file():
            return path.parent / "config.json"
    return None


def steps_for(action):
    """One Daily Launcher action -> routine steps (text). [] if there's no way to say it."""
    kind = action.get("type")
    if kind == "open" and action.get("target"):
        return [f"open {action['target']}"]
    if kind == "explorer-tabs":
        return [f"open {p}" for p in action.get("paths") or [] if p]
    if kind == "wait":
        return [f"wait {float(action.get('seconds') or 1):g} seconds"]
    if kind in ("project", "terminal") and action.get("path"):
        path = action["path"]
        steps = [f"open {path}"] if action.get("openFolder") else []
        command = action.get("command", "npm run dev" if kind == "project" else "")
        steps.append(f"run {command} in {path}" if command else f"open a terminal in {path}")
        editor = action.get("editor")
        if editor is True:
            steps.append(f"open {path} in vs code")
        elif isinstance(editor, str) and editor.strip():
            steps.append(f"run {editor.strip()} . in {path}")
        return steps
    if kind == "command" and action.get("command"):
        return [f"run {action['command']} in {action.get('cwd') or '~'}"]
    return []


def _label(text):
    words = re.sub(r"[()\[\]{}:,_-]+", " ", str(text)).split()      # the way routine names are said
    return " ".join(w if w.isupper() or any(c.isdigit() for c in w) else w.capitalize() for w in words)


def to_routines(config):
    """config.json contents -> ({routine name: [steps]}, [notes about anything left out])."""
    out, notes = {}, []
    for mode in config.get("modes") or []:
        name = _label(mode.get("label") or "")
        if not name:
            continue
        groups = [(name, mode.get("actions") or [])]
        if mode.get("choices"):
            groups = [(f"{name} {_label(c.get('label') or '')}".strip(), c.get("actions") or [])
                      for c in mode["choices"]]
        for label, actions in groups:
            steps = []
            for action in actions:
                made = steps_for(action)
                if not made:
                    notes.append(f"{label}: skipped a '{action.get('type', '?')}' action I can't do yet")
                steps += made
            if steps:
                out[label] = steps
    return out, notes


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
