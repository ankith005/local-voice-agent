"""What each tool actually does on the computer.

Two safety ideas:
- **Allowlist.** Tools only act on things listed in your settings (modes, apps, games,
  sites). The model can pick from them, but it can't make the agent run any program
  it likes.
- **One door to the system.** Every real action goes through `System`. Tests and
  --dry-run swap in `DryRunSystem`, which only records what would have happened.
"""
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from agent import discover, online, persona, projects
from agent.permissions import Permissions

URI = re.compile(r"^[a-z][a-z0-9+.-]+:", re.I)  # https:, steam:, spotify: (not C:)
FILLER = {"the", "a", "an", "app", "application", "game", "website", "site", "my", "please"}


# ---------------------------------------------------------------- the system door

class System:
    """Performs real actions (Windows first; Linux/macOS where easy)."""

    dry_run = False

    def open(self, target):
        """A URL, steam://, file, folder or program, with whatever Windows uses for it."""
        if sys.platform == "win32":
            os.startfile(target)  # noqa: S606 - target comes from the allowlist
        else:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(self, command):
        """A command line, e.g. `code` or `node launcher.js --mode Work`. Runs in the background."""
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(command, shell=True, creationflags=flags,  # noqa: S602 - command comes from the allowlist
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def terminal(self, folder, command, title="Agent"):
        """A new terminal window in `folder` running `command`; it stays open."""
        if sys.platform == "win32":
            inner = f'cmd /k "{command}"' if command else "cmd"
            subprocess.Popen(f'start "{title}" /D "{folder}" {inner}', shell=True,  # noqa: S602
                             creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.Popen(command, shell=True, cwd=folder,  # noqa: S602
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def fetch(self, url, timeout=10):
        """Read a web page or API. Only called after the user approved going online."""
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (local-voice-agent)"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https URLs
            return response.read().decode("utf-8", errors="replace")

    def notify(self, text):
        print(f"\n⏰ {text}")
        if sys.platform == "win32":
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)


class DryRunSystem(System):
    """Records actions instead of doing them. Used by --dry-run and by the tests."""

    dry_run = True

    def __init__(self, echo=True, real_fetch=False, pages=None):
        self.done = []
        self.echo = echo
        self.real_fetch = real_fetch  # --dry-run: reading the web changes nothing, so allow it
        self.pages = pages or {}      # tests: {"part of url": "reply text"}

    def fetch(self, url, timeout=10):
        self.record("fetch", url)
        if self.real_fetch:
            return super().fetch(url, timeout)
        for part, reply in self.pages.items():
            if part in url:
                return reply
        raise OSError("no internet in tests")

    def record(self, kind, value):
        self.done.append((kind, value))
        if self.echo:
            print(f"   [dry-run] {kind}: {value}")

    def open(self, target):
        self.record("open", target)

    def run(self, command):
        self.record("run", command)

    def notify(self, text):
        self.record("notify", text)

    def terminal(self, folder, command, title="Agent"):
        self.record("terminal", f"{folder} > {command}")


# ---------------------------------------------------------------- finding names

def normalize(text):
    text = str(text).lower().replace(" dot ", ".")
    text = re.sub(r"[^a-z0-9.:/ ]+", " ", text)
    text = re.sub(r"\.(?![a-z0-9])|(?<![a-z0-9])\.", " ", text)  # keep dots only inside words (claude.ai)
    words = [w for w in text.split() if w not in FILLER]
    return " ".join(words)


def lookup(name, table):
    """The key in `table` that best matches a spoken name, or None.
    Exact first, then one containing the other ("counter strike" ~ "counter strike 2"),
    then a close spelling ("spotfy" ~ "spotify")."""
    wanted = normalize(name)
    if not wanted:
        return None
    keys = {normalize(k): k for k in table}
    if wanted in keys:
        return keys[wanted]
    if len(wanted) >= 3:
        for norm_key, key in keys.items():
            if wanted in norm_key or (len(norm_key) >= 3 and norm_key in wanted):
                return key
    close = difflib.get_close_matches(wanted, list(keys), n=1, cutoff=0.75)
    return keys[close[0]] if close else None


def explain(error, target):
    """Turn a Windows launch error into a sentence."""
    code = getattr(error, "winerror", None)
    scheme = target.split(":", 1)[0] if URI.match(target) else ""
    if code == -2147221003 and scheme:  # no program registered for this kind of link
        app = {"steam": "Steam", "epic": "Epic Games", "spotify": "Spotify"}.get(scheme, f"'{scheme}:' links")
        return f"nothing on this PC opens {app} links (is {app} installed?)."
    if code == 2 or isinstance(error, FileNotFoundError):
        return "the file isn't there any more."
    return f"{error}."


def is_target(value):
    """True if `value` should be opened (URL, URI, existing path) rather than run as a command."""
    return bool(URI.match(value)) or Path(value).exists()


# ---------------------------------------------------------------- tools

@dataclass
class Result:
    text: str          # short sentence for the user (and later, spoken)
    ok: bool = True
    info: bool = False  # True: the model should read this and answer from it
    data: dict = field(default_factory=dict)


BROWSE = re.compile(r"^\s*(?:browse|list|show)\b|\b(?:list|browse|show)\b.*\b(?:folders?|directories|drive)\b", re.I)
SPECIAL_FOLDERS = {"downloads": "Downloads", "documents": "Documents", "docs": "Documents", "desktop": "Desktop",
                   "pictures": "Pictures", "photos": "Pictures", "videos": "Videos", "music": "Music"}
KINDS = {"app": "apps", "game": "games", "site": "sites"}
KIND_WORDS = {"app": "app", "apps": "app", "application": "app", "program": "app", "software": "app",
              "game": "game", "games": "game", "site": "site", "sites": "site", "website": "site", "web": "site"}
VERB = {"app": "Opening", "game": "Launching", "site": "Opening"}
WEB_ADDRESS = re.compile(r"(https?://)?[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?")


class Tools:
    """The agent's tools. `call(name, args)` is the single entry point.

    How it talks back to you while working (typed now, spoken in phase 2):
      confirm(question) -> bool      yes/no
      ask(question) -> str           free answer ("" = skip)
      choose(question, options) -> index or None
      inform(message)                a progress note, no answer needed
    """

    INFO_TOOLS = {"search_notes"}

    def __init__(self, settings, system=None, confirm=None, ask=None, choose=None, inform=None, root="."):
        self.settings = settings
        self.system = system or System()
        self.confirm = confirm or (lambda question: False)  # defaults: never say yes, never answer
        self.ask = ask or (lambda question: "")
        self.choose = choose or (lambda question, options: None)
        self.inform = inform or (lambda message: None)  # tell the user what it's doing (spoken in phase 2)
        self.root = Path(root)
        agent_cfg = settings.get("agent") or {}
        self.added_path = self.root / agent_cfg.get("added_file", "added.local.yaml")
        self.permissions = Permissions(self.root / agent_cfg.get("permissions_file", "permissions.local.yaml"),
                                       confirm=self.confirm, ask=self.ask, remember=not self.system.dry_run)
        vscode = agent_cfg.get("vscode_state", "auto")  # VS Code's recent-folders file; "" turns it off
        self.vscode_state = projects.vscode_state_file() if vscode == "auto" else (Path(vscode) if vscode else None)
        folders = agent_cfg.get("shortcut_folders")
        self.shortcut_folders = [Path(f) for f in folders] if folders is not None else discover.default_shortcut_folders()
        self.log_path = self.root / agent_cfg.get("log_file", "logs/actions.jsonl")
        self.notes_dir = self.root / agent_cfg.get("notes_folder", "teach")
        self.search_url = agent_cfg.get("search_url", "https://duckduckgo.com/?q={query}")
        self.timers = []
        self.current_folder = None  # last folder opened or listed: "this drive", "here"

    # -- entry point -------------------------------------------------------------

    def use(self, confirm, ask, choose, inform):
        """Switch how questions reach the user (typing -> voice). Permissions ask through these too."""
        self.confirm, self.ask, self.choose, self.inform = confirm, ask, choose, inform
        self.permissions.confirm, self.permissions.ask = confirm, ask
    def call(self, name, args):
        handler = getattr(self, f"tool_{name}", None)
        if handler is None:
            result = Result(f"I don't have a tool called {name}.", ok=False)
        elif not isinstance(args, dict):
            result = Result(f"The model sent unusable details for {name}.", ok=False)
        else:
            try:
                result = handler(**args)
            except TypeError as e:  # missing or unexpected arguments
                result = Result(f"The model sent wrong details for {name} ({e}).", ok=False)
            except Exception as e:  # the action itself failed (program missing, etc.)
                result = Result(f"That didn't work: {e}", ok=False)
        self._log(name, args, result)
        return result

    def _log(self, name, args, result):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"time": datetime.now().isoformat(timespec="seconds"), "tool": name, "args": args,
                 "ok": result.ok, "result": result.text, "dry_run": self.system.dry_run}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _launch(self, value):
        if is_target(value):
            self.system.open(value)
        else:
            self.system.run(value)

    def _not_listed(self, kind, name, table):
        known = ", ".join(sorted(table)) or "none yet"
        hint = f"Say 'add {kind} {name}' to add it, or list it in config.local.yaml." if kind in KINDS else \
            f"Add it under '{kind}s' in config.local.yaml."
        return Result(f"I don't know the {kind} '{name}'. {hint} Known {kind}s: {known}.", ok=False)

    # -- learning new apps, games and sites -------------------------------------------
    def _open_item(self, kind, name):
        table = self.settings[KINDS[kind]]
        key = lookup(name, table)
        if key:
            try:
                self._launch(table[key])
            except OSError as e:
                return Result(f"I couldn't open {key}: {explain(e, table[key])} If it moved or was removed, "
                              f"say 'add {kind} {key}' to give its new location.", ok=False)
            return Result(f"{VERB[kind]} {key}.")
        if kind == "site":  # not listed, but clearly a web address ("claude.ai"): fine to open
            address = normalize(name).replace(" ", "")
            if WEB_ADDRESS.fullmatch(address):
                url = address if address.startswith("http") else f"https://{address}"
                self.system.open(url)
                return Result(f"Opening {url}.")
        return self._learn(kind, name, then_open=True)

    def _learn(self, kind, name, location=None, then_open=False):
        """Find where `name` lives (shortcuts, then ask the user), save it, optionally open it."""
        name = normalize(name)
        if not name:
            return Result(f"Which {kind} do you mean?", ok=False)
        table = self.settings[KINDS[kind]]
        target = None

        if location:
            target = self._resolve_location(kind, name, location)
            if not target:
                return Result(f"I couldn't find anything at '{location}'.", ok=False)

        if target is None and kind != "site" and self.shortcut_folders and self.permissions.request_group(
                self.shortcut_folders, "May I look at your Start menu and Desktop shortcuts to find it? "
                                       "Nothing leaves this PC."):  # 1. look in shortcuts
            found = discover.find_shortcuts(name, self.shortcut_folders)
        else:
            found = []
        if target is None and kind != "site":
            if len(found) == 1:
                label, path = found[0]
                if self.confirm(f"I found '{label}' in your shortcuts. Add it as the {kind} '{name}'?"):
                    target = str(path)
            elif found:
                choice = self.choose(f"Which of these is the {kind} '{name}'?", [label for label, _ in found])
                if choice is not None:
                    target = str(found[choice][1])

        if target is None:  # 2. ask the user
            question = (f"I don't know the {kind} '{name}' yet. " +
                        ("What's its web address?" if kind == "site" else
                         "Where is it? Give the path to its .exe, shortcut or folder, or a link."))
            answer = (self.ask(question) or "").strip()
            if not answer:
                return self._not_listed(kind, name, table)
            target = self._resolve_location(kind, name, answer)
            if not target:
                return Result(f"I couldn't find anything at '{answer}'. Try the full path to its folder or .exe.", ok=False)

        self._remember(kind, name, target)
        if then_open:
            self._launch(target)
            return Result(f"Added {name} to your {kind}s. {VERB[kind]} it.")
        return Result(f"Added {name} to your {kind}s.")

    def _resolve_location(self, kind, name, text):
        """A link, a file, a folder (typed or spoken) -> the thing to open, or None."""
        text = str(text).strip().strip('"').strip("'").strip()
        if not text:
            return None
        if URI.match(text):
            return text
        if kind == "site":
            address = text.lower().replace(" dot ", ".").replace(" ", "")
            return (address if address.startswith("http") else f"https://{address}") if WEB_ADDRESS.fullmatch(address) else None
        path = Path(text)
        if path.is_file():
            return str(path)
        folder = path if path.is_dir() else discover.spoken_folder(text)
        if folder is None:
            return None
        self.permissions.allow_for_now(folder)  # the user named it themselves
        programs = discover.programs_in(folder, name)
        if not programs:
            return None
        clear_winner = len(programs) == 1 or (
            discover.similarity(name, programs[0].stem) >= 0.85 > discover.similarity(name, programs[1].stem) + 0.25)
        if clear_winner:
            return str(programs[0])
        choice = self.choose(f"Which program in {folder} is the {kind} '{name}'?",
                             [str(p.relative_to(folder)) for p in programs])
        return str(programs[choice]) if choice is not None else None

    def _remember(self, kind, name, target):
        self.settings[KINDS[kind]][name] = target
        self._save(KINDS[kind], name, target)

    def _save(self, table, name, value):
        """Save to added.local.yaml (kept apart from your hand-written config.local.yaml)."""
        if self.system.dry_run:
            self.system.record("save", f"{table}: {name} = {value}")
            return
        data = {}
        if self.added_path.exists():
            data = yaml.safe_load(self.added_path.read_text(encoding="utf-8")) or {}
        data.setdefault(table, {})[name] = value
        header = ("# Added by the agent when you said 'add ...' or answered its questions.\n"
                  "# Safe to edit or delete. Kept out of git (*.local.yaml).\n")
        self.added_path.write_text(header + yaml.safe_dump(data, sort_keys=True, allow_unicode=True), encoding="utf-8")

    # -- the tools (names match agent/tools.py) ----------------------------------------
    def tool_run_mode(self, mode, **_):
        modes = self.settings["modes"]
        key = lookup(mode, modes)
        if not key:
            return self._setup_mode(mode, offer=True)
        value = modes[key]
        if isinstance(value, dict):
            self._run_steps(value.get("steps") or [])
        else:  # a command or link, e.g. Daily Launcher: node launcher.js --mode Work
            self._launch(value)
        return Result(f"Starting {key}.")

    HERE_WORDS = {"this drive", "this", "here", "it", "there", "that", "current", "this one", "same", "this folder"}
    RUNNABLE = {".exe", ".bat", ".cmd", ".ps1", ".msi", ".vbs", ".com", ".scr"}

    def _folder_for(self, path, inside=None, search_elsewhere=True):
        """A folder from a path, a drive, "downloads", "this", or a name ("android",
        "android/loadkom"). Names are looked for in `inside` (or the current folder) first,
        then in the folders the user allowed. None if not found."""
        word = normalize(path).replace("folder", "").strip()
        if word in SPECIAL_FOLDERS:
            return Path.home() / SPECIAL_FOLDERS[word]
        if word in self.HERE_WORDS:
            return self.current_folder                 # the folder you were just working with
        folder = self._as_folder(path)
        if folder and folder.is_dir():
            return folder
        name = re.sub(r"\b(?:folder|directory|dir)\b", "", str(path), flags=re.I).strip()
        parts = [p for p in re.split(r"[\\/]+", name) if p.strip()]
        if not parts:
            return None

        # the first part: inside the given/current folder first (typos OK there), then allowed folders
        found = []
        near = Path(inside) if inside else self.current_folder
        if near and Path(near).is_dir() and self.permissions.is_allowed(near):
            found = projects.find_folders(parts[0], [near], max_depth=3, min_score=0.75)
        if not found and not inside:
            found = projects.find_folders(parts[0], self.permissions.roots())
        if not found and search_elsewhere and not inside and not self.permissions.roots():
            where = self.ask(f"I don't know where '{parts[0]}' is. Which folder or drive should I look in? (e.g. P:)") or ""
            place = self._as_folder(where)
            if place and self.permissions.request(place, f"to find the folder '{parts[0]}'"):
                found = projects.find_folders(parts[0], [place])
        folder = self._pick_folder(found, parts[0])

        # the rest: "android/loadkom" -> loadkom inside android
        for part in parts[1:]:
            if folder is None:
                return None
            found = projects.find_folders(part, [folder], max_depth=3, min_score=0.75)
            folder = self._pick_folder(found, part)
        return folder

    def _pick_folder(self, found, name):
        exact = [f for f in found if discover.squash(f.name) == discover.squash(name)]
        if len(exact) == 1:  # exactly one folder with that name: no need to ask
            return exact[0]
        if len(found) == 1:
            return found[0] if self.confirm(f"Found {found[0]}. Is that it?") else None
        if found:
            choice = self.choose(f"Which '{name}'?", [str(f) for f in found])
            return found[choice] if choice is not None else None
        return None

    def _folder_not_found(self, name):
        """Offer ways forward instead of giving up."""
        options = []
        if self.current_folder:
            options.append(f"Look inside {self.current_folder} and pick it from a list")
        options += ["Search another folder or drive", "Cancel"]
        choice = self.choose(f"I couldn't find '{name}'. What would you like?", options)
        picked = options[choice] if choice is not None else "Cancel"
        if picked.startswith("Look inside"):
            return self._navigate(self.current_folder, ask_first=False)
        if picked.startswith("Search another"):
            place = self._as_folder(self.ask("Which folder or drive should I search? (e.g. P: or D:\\Projects)") or "")
            if place and self.permissions.request(place, f"to find the folder '{name}'"):
                found = projects.find_folders(name, [place], min_score=0.75)
                folder = self._pick_folder(found, name)
                if folder:
                    return self._navigate(folder)
                self.inform(f"Not there either. Here's what's in {place}:")
                return self._navigate(place, ask_first=False)
        return Result("OK.", ok=False)

    def _navigate(self, folder, ask_first=True, limit=40):
        """Go through folders by numbers until the user opens something or stops."""
        folder = Path(folder)
        self.current_folder = folder
        if ask_first:
            options = ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"]
            choice = self.choose(f"Found {folder}. What would you like?", options)
            if choice is None or choice == 0:  # Enter: the usual thing, open it
                self.system.open(str(folder))
                return Result(f"Opening {folder}.")
            if choice == 2:
                self.system.run(f'code "{folder}"')
                return Result(f"Opening {folder} in VS Code.")
        while True:
            if not self.permissions.request(folder, "to list what's in it so you can pick"):
                return Result("OK, I won't look inside.", ok=False)
            self.current_folder = folder
            dirs = projects.subfolders(folder)
            try:
                files = sorted((f for f in folder.iterdir() if f.is_file() and not f.name.startswith(".")),
                               key=lambda f: f.name.lower())
            except OSError:
                files = []
            items = (dirs + files)[:limit]
            commands = projects.detect(folder, self.permissions.is_allowed)["commands"][:2]
            entries = [("📂 Open this folder in File Explorer", ("explorer", None)),
                       ("💻 Open this folder in VS Code", ("vscode", None)),
                       ("🖥 Open a terminal here", ("terminal", None))]
            entries += [(f"▶ Run {c}", ("run", c)) for c in commands]
            entries += [(f"{d.name}\\" if d.is_dir() else d.name, ("item", d)) for d in items]
            if not self._too_broad(folder):
                entries.append(("⬆ Up one level", ("up", None)))
            more = f" (showing {limit} of {len(dirs) + len(files)})" if len(dirs) + len(files) > limit else ""
            choice = self.choose(f"In {folder}{more}:", [label for label, _ in entries])
            if choice is None:
                return Result(f"OK, I'm in {folder}. Say 'open … in that' or 'run this' to go on from here.")
            action, value = entries[choice][1]
            if action == "explorer":
                self.system.open(str(folder))
                return Result(f"Opening {folder}.")
            if action == "vscode":
                self.system.run(f'code "{folder}"')
                return Result(f"Opening {folder} in VS Code.")
            if action == "terminal":
                self.system.terminal(str(folder), "", folder.name)
                return Result(f"Opened a terminal in {folder}.")
            if action == "run":
                self.system.terminal(str(folder), value, folder.name)
                return Result(f"Running {value} in {folder.name}.")
            if action == "up":
                folder = folder.parent
                continue
            if value.is_dir():
                folder = value
                continue
            if value.suffix.lower() in self.RUNNABLE and not self.confirm(f"{value.name} is a program. Run it?"):
                continue
            self.system.open(str(value))
            return Result(f"Opening {value}.")

    def tool_open_folder(self, path, inside=None, **_):
        """Find a folder and ask what to do with it: open in Explorer, look inside here
        (numbered lists, all the way down to a file), or open in VS Code."""
        if inside and normalize(inside) in self.HERE_WORDS:
            inside = self.current_folder
        folder = self._folder_for(path, inside=inside)
        if not folder or not Path(folder).is_dir():
            name = re.sub(r"\b(?:folder|directory|dir)\b", "", str(path), flags=re.I).strip()
            return self._folder_not_found(name or str(path))
        return self._navigate(folder)

    def _here_or(self, path):
        if not path or normalize(path) in self.HERE_WORDS | {"project", "this project", "the project", "folder"}:
            return self.current_folder
        return self._folder_for(path)

    def tool_open_terminal(self, path="this", command="", **_):
        """A terminal window in a folder ("open a terminal here")."""
        folder = self._here_or(path)
        if not folder or not Path(folder).is_dir():
            return Result("Which folder? Say 'open android folder' first, or give a path.", ok=False)
        self.current_folder = Path(folder)
        self.system.terminal(str(folder), command or "", Path(folder).name)
        return Result(f"Opened a terminal in {folder}" + (f" running {command}." if command else "."))

    def tool_run_project(self, path="this", **_):
        """Start a project with its usual command ("run this", "run the backend")."""
        folder = self._here_or(path)
        if not folder or not Path(folder).is_dir():
            return Result("Which project? Say 'open android folder' and go to it first, or give its name.", ok=False)
        folder = Path(folder)
        self.current_folder = folder
        readable = self.permissions.request_folder_or_files(folder, "to see how the project starts")
        info = projects.detect(folder, readable)
        commands = info["commands"]
        if len(commands) == 1:
            command = commands[0]
        elif commands:
            choice = self.choose(f"How should {folder.name} start?", commands + ["Type a different command"])
            command = commands[choice] if choice is not None and choice < len(commands) else None
        else:
            command = None
        if not command:
            command = (self.ask(f"How do you start {folder.name}? Type the command.") or "").strip()
        if not command:
            return Result("OK, not running anything.", ok=False)
        self.system.terminal(str(folder), command, folder.name)
        return Result(f"Running {command} in {folder.name}.")

    def tool_list_folder(self, path, inside=None, **_):
        """Say what's inside a folder (names only), after permission."""
        if inside and normalize(inside) in self.HERE_WORDS:
            inside = self.current_folder
        folder = self._folder_for(path, inside=inside)
        if not folder or not Path(folder).is_dir():
            return Result(f"I couldn't find the folder '{path}'.", ok=False)
        if not self.permissions.request(folder, "to list what's in it"):
            return Result("OK, I won't look inside.", ok=False)
        self.current_folder = Path(folder)
        folders = projects.subfolders(folder)
        try:
            files = sorted(f.name for f in folder.iterdir() if f.is_file() and not f.name.startswith("."))
        except OSError:
            files = []
        parts = []
        if folders:
            parts.append(f"{len(folders)} folder{'s' if len(folders) != 1 else ''}: " +
                         ", ".join(d.name for d in folders[:30]) + (" …" if len(folders) > 30 else ""))
        if files:
            parts.append(f"{len(files)} file{'s' if len(files) != 1 else ''}: " +
                         ", ".join(files[:15]) + (" …" if len(files) > 15 else ""))
        return Result(f"In {folder}: {'; '.join(parts) if parts else 'nothing'}.")

    def tool_introduce(self, **_):
        return Result(persona.introduction(self.settings))

    def tool_rename(self, name, **_):
        """Give the assistant a new name ("call yourself Max"); "Shiro" goes back to the default."""
        new = " ".join(str(name).strip().strip(".!?\"'").split())[:30]
        if not new:
            return Result("What should I be called?", ok=False)
        new = new[0].upper() + new[1:]
        old = persona.name(self.settings)
        if new.lower() == old.lower():
            return Result(f"I'm already {old}.")
        if not self.confirm(f"Call me {new} from now on?"):
            return Result(f"OK, I'll stay {old}.")
        self.settings.setdefault("assistant", {})["name"] = new
        self._save("assistant", "name", new)
        if new.lower() == persona.DEFAULT_NAME.lower():
            return Result("Shiro again. Good to be back.")
        return Result(f"Got it, I'm {new} now. Say 'go back to Shiro' if you miss the old name.")

    def tool_setup_mode(self, name, **_):
        return self._setup_mode(name, offer=False)

    # -- modes made of steps ------------------------------------------------------------
    def _run_steps(self, steps):
        for step in steps:
            if "project" in step:
                folder = step["project"]
                command = step.get("command") or ""
                if step.get("git_status"):
                    command = f"git status & {command}" if command else "git status"
                if command:
                    self.system.terminal(folder, command, step.get("title") or Path(folder).name)
                if step.get("open_folder") or not command:
                    self.system.open(folder)
                if step.get("editor"):
                    self.system.run(f'code "{folder}"')
            elif "open" in step:
                self._launch(step["open"])
            elif "wait" in step and not self.system.dry_run:
                time.sleep(min(float(step["wait"]), 30))

    def _setup_mode(self, name, offer):
        """A short conversation that builds a mode (projects, how they start, git, extras)."""
        label = " ".join(w.capitalize() for w in normalize(name).split()) or "Work"
        if offer and not self.confirm(f"I don't have a {label} setup yet. Want to set one up now?"):
            return Result(f"OK. Say 'set up {label.lower()}' whenever you like.", ok=False)
        steps = []
        while True:
            folder = self._ask_for_project(first=not any("project" in s for s in steps))
            if folder is None:
                break
            steps += self._project_steps(folder)
        steps += self._extra_steps(label)
        if not steps:
            return Result(f"Nothing added, so no {label} setup yet.", ok=False)

        self.settings["modes"][label] = {"steps": steps}
        self._save("modes", label, {"steps": steps})
        names = [Path(s["project"]).name for s in steps if "project" in s]
        summary = f"Saved your {label} setup" + (f" with {', '.join(names)}" if names else "") + "."
        if self.confirm(f"{summary} Start it now?"):
            self._run_steps(steps)
            return Result(f"{summary} Starting it.")
        return Result(f"{summary} Say 'start {label.lower()}' to run it.")

    def _ask_for_project(self, first):
        question = ("Which project folder? Give a path, or just its name." if first else
                    "Add another project? Give a folder or name, or press Enter to finish.")
        while True:
            answer = (self.ask(question) or "").strip().strip('"')
            if not answer:
                return None
            if BROWSE.search(answer):                       # "browse", "list folders in this drive"
                where = re.search(r"\b(?:in|on|inside|under|of)\s+(.+)$", answer, re.I)
                start = self._as_folder(where.group(1)) if where else None   # "this drive" -> None
                chosen = self._browse(start or self._browse_start())
                if chosen:
                    return chosen
                question = "Which project folder? Give a path or name, or say 'browse'."
                continue
            name, place = answer, None
            search = discover.parse_search(answer)        # "search P:", "find backend in P:"
            if search:
                name, where = search
                place = self._as_folder(where) if where else None
                if where and not place:
                    question = f"I couldn't find the place '{where}'. Which project folder?"
                    continue
            else:
                # Naming a folder lets the agent find it; reading inside it is asked separately.
                folder = self._as_folder(answer)
                if folder and (Path(discover.clean_location(answer)).is_dir() or self.confirm(f"Is it {folder}?")):
                    if not self._too_broad(folder):
                        return folder
                    name, place = None, folder                  # "P:" is a place to search, not a project

            if place and not name:
                name = (self.ask(f"What's the project folder called? I'll look for it in {place}.") or "").strip()
                if not name:
                    continue
            if place:
                found = projects.find_folders(name, [place]) if self.permissions.request(
                    place, "to search it for project folders by name") else []
            else:
                found = self._find_project_folder(name)
            chosen = self._pick(found, name)
            if chosen:
                return chosen
            if place and self.confirm(f"I couldn't find '{name}'. Want to browse the folders in {place}?"):
                chosen = self._browse(place)
                if chosen:
                    return chosen
            question = f"I couldn't find '{name}'. Try another name, the full path, or say 'browse'."

    def _browse_start(self):
        roots = self.permissions.roots()
        if roots:
            return roots[0]
        answer = self.ask("Where should I start browsing? (e.g. P: or P:\\Personal project)") or ""
        return self._as_folder(answer)

    def _browse(self, folder, limit=25):
        """Pick a folder step by step from numbered lists of subfolders."""
        folder = Path(folder) if folder else None
        while folder:
            if not self.permissions.request(folder, "to list the folders in it so you can pick one"):
                return None
            children = projects.subfolders(folder)
            shown = children[:limit]
            use = [] if self._too_broad(folder) else [f"✓ Use this folder ({folder.name})"]
            up = [] if self._too_broad(folder) else ["⬆ Up one level"]
            options = use + [d.name for d in shown] + up + ["Type a name instead"]
            more = f" (showing {limit} of {len(children)})" if len(children) > limit else ""
            choice = self.choose(f"In {folder}{more}:", options)
            if choice is None:
                return None
            picked = options[choice]
            if use and choice == 0:
                return folder
            if picked == "⬆ Up one level":
                folder = folder.parent
            elif picked == "Type a name instead":
                name = (self.ask(f"Which folder in {folder}?") or "").strip()
                match = [d for d in children if discover.similarity(name, d.name) >= 0.85] if name else []
                folder = match[0] if match else folder
            else:
                folder = shown[choice - len(use)]
        return None

    @staticmethod
    def _too_broad(folder):
        """A whole drive (or filesystem root) is a place to search, never a project."""
        folder = Path(folder)
        return folder.parent == folder

    def _pick(self, found, name):
        if len(found) == 1 and self.confirm(f"Found {found[0]}. Is that it?"):
            return found[0]
        if len(found) > 1:
            choice = self.choose(f"Which one is '{name}'?", [str(f) for f in found])
            if choice is not None:
                return found[choice]
        return None

    def _find_project_folder(self, name):
        # 1. folders you already allowed
        found = projects.find_folders(name, self.permissions.roots())
        if found:
            return found
        # 2. VS Code's recent folders: the folder itself, or inside one of them
        state = self.vscode_state
        vscode_files = [f for f in (state, state.with_name("storage.json")) if f.exists()] if state else []
        if vscode_files and self.permissions.request_group(
                vscode_files, "May I read VS Code's list of recently opened folders, to find your project? "
                              "Nothing leaves this PC."):
            folders, why = projects.vscode_recent(state)
            recent = [f for f in folders if f.is_dir()]
            matches = [f for f in recent if discover.similarity(name, f.name) >= 0.85]
            if matches:
                return matches
            if recent:
                self.inform(f"'{name}' isn't one of the {len(recent)} folders you opened recently in VS Code.")
                if self.permissions.request_group(
                        recent, f"May I search inside those {len(recent)} recent folders for '{name}'? "
                                "Nothing leaves this PC."):
                    found = projects.find_folders(name, recent, max_depth=3)
                    if found:
                        return found
            else:
                self.inform(f"I couldn't get recent folders from VS Code ({why}).")
        # 3. ask where to look
        answer = self.ask("Which folder are your projects in? (e.g. P:\\Personal project, or just P: for the whole "
                          "drive) I'll search inside it.") or ""
        root = self._as_folder(answer)
        if root and self.permissions.request(root, "to search it for project folders by name"):
            self.inform(f"Searching {root}…")
            return projects.find_folders(name, [root])
        if answer.strip():
            self.inform(f"I couldn't find a folder called '{answer.strip()}'.")
        return []

    @staticmethod
    def _as_folder(answer):
        """A typed or spoken location -> existing folder, or None."""
        text = discover.clean_location(answer)
        if text and Path(text).is_dir():
            return Path(text)
        return discover.spoken_folder(text) if text else None

    def _project_steps(self, folder):
        readable = self.permissions.request_folder_or_files(
            folder, "to see how the project starts and check its git info")
        while not projects.looks_like_project(folder, readable) and projects.subfolders(folder):
            choice = self.choose(f"{folder.name} doesn't look like a project (no package.json, .git and so on). "
                                 "What now?", ["Browse inside it", "Use it anyway"])
            if choice != 0:
                break
            inner = self._browse(folder)
            if not inner or inner == folder:
                break
            folder = inner
            readable = self.permissions.request_folder_or_files(
                folder, "to see how the project starts and check its git info")
        info = projects.detect(folder, readable)
        what = f"It's a {info['type']} project. " if info["type"] else ""

        options = info["commands"] + ["Type a different command", "Just open the folder"]
        if info["commands"]:
            choice = self.choose(f"{what}How should {folder.name} start?", options)
            command = options[choice] if choice is not None else None
        else:
            command = "Type a different command"
        if command == "Type a different command":
            command = (self.ask(f"How do you start {folder.name}? Type the command, "
                                "or press Enter to just open the folder.") or "").strip() or None
        elif command == "Just open the folder":
            command = None

        step = {"project": str(folder), "title": folder.name, "command": command,
                "editor": self.confirm(f"Open {folder.name} in VS Code too?")}
        steps = [step]
        git = info["git"]
        if git:
            last = git.get("last_commit")
            when = f" (last commit {last['ago']}: \"{last['message']}\")" if last else ""
            where = f"It's on {git['host']}" if git.get("url") else "It's a git repository"
            if git.get("url"):
                options = [f"Open its {git['host']} page", "Show git status in its terminal", "Both", "Neither"]
                choice = self.choose(f"{where}{when}. Also:", options)
                if choice in (0, 2):
                    steps.append({"open": git["url"]})
                step["git_status"] = choice in (1, 2)
            else:
                step["git_status"] = self.confirm(f"{where}{when}. Show git status in its terminal?")
        return steps

    def _extra_steps(self, label):
        answer = (self.ask(f"Anything else to open for {label}, like a site or app? "
                           "Give names separated by commas, or press Enter to finish.") or "").strip()
        steps = []
        for name in [n.strip() for n in answer.split(",") if n.strip()]:
            for table in ("sites", "apps", "games"):
                key = lookup(name, self.settings[table])
                if key:
                    steps.append({"open": self.settings[table][key]})
                    break
            else:
                address = normalize(name).replace(" ", "")
                if WEB_ADDRESS.fullmatch(address):
                    steps.append({"open": address if address.startswith("http") else f"https://{address}"})
        return steps

    def tool_launch_game(self, game, **_):
        return self._open_item("game", game)

    def tool_open_app(self, app, **_):
        return self._open_item("app", app)

    def tool_open_website(self, site, **_):
        return self._open_item("site", site)

    def tool_add_item(self, kind, name, location=None, **_):
        kind = KIND_WORDS.get(str(kind).lower().strip())
        if not kind:
            return Result("I can add apps, games and websites.", ok=False)
        if not location and lookup(name, self.settings[KINDS[kind]]) == normalize(name):
            if not self.confirm(f"{normalize(name)} is already in your {kind}s. Change where it is?"):
                return Result(f"{normalize(name)} is already in your {kind}s.")
        result = self._learn(kind, name, location)
        target = self.settings[KINDS[kind]].get(normalize(name))
        if result.ok and target and self.confirm(f"{'Launch' if kind == 'game' else 'Open'} {normalize(name)} now?"):
            self._launch(target)
            result.text += f" {VERB[kind]} it."
        return result

    def tool_web_search(self, query, reason="", **_):
        if not self.confirm(f'I want to search the web for "{query}". OK?'):
            return Result("OK, I won't search.")
        try:
            results = online.parse_search(self.system.fetch(online.search_url(query)))
        except Exception:
            results = []
        if not results:  # blocked or offline: fall back to showing the search in the browser
            self.system.open(self.search_url.format(query=urllib.parse.quote_plus(query)))
            return Result(f"I couldn't read the results, so I opened the search for {query} in your browser.")
        return Result(online.format_search(query, results), info=True, data={"results": results})

    def tool_get_weather(self, place, **_):
        if not self.confirm(f"I want to check the weather for {place} online (open-meteo.com). OK?"):
            return Result("OK, I won't check.")
        try:
            where = online.parse_geocode(self.system.fetch(online.geocode_url(place)))
            if not where:
                return Result(f"I couldn't find a place called {place}.", ok=False)
            unit = (self.settings.get("agent") or {}).get("temperature_unit", "celsius")
            report = self.system.fetch(online.forecast_url(where["lat"], where["lon"], unit))
            return Result(online.format_weather(where["name"], report), info=True)
        except Exception as e:
            return Result(f"I couldn't get the weather ({e}).", ok=False)

    def tool_set_timer(self, minutes, label="", **_):
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            return Result(f"'{minutes}' isn't a number of minutes.", ok=False)
        if not 0 < minutes <= 24 * 60:
            return Result("Timers can be up to 24 hours.", ok=False)
        message = f"Timer done{': ' + label if label else ''} ({minutes:g} min)."
        timer = threading.Timer(minutes * 60, self.system.notify, args=[message])
        timer.daemon = True
        timer.start()
        self.timers.append(timer)
        return Result(f"Timer set for {minutes:g} minutes{' for ' + label if label else ''}.")

    def tool_search_notes(self, query, **_):
        """Simple keyword search for now; phase 3 replaces it with a proper local index."""
        files = [p for p in self.notes_dir.rglob("*") if p.suffix.lower() in {".md", ".txt"}] if self.notes_dir.exists() else []
        if not files:
            return Result(f"Your notes folder ({self.notes_dir.name}/) is empty. Add .md or .txt files to it.",
                          ok=False, info=True)
        words = {w for w in normalize(query).split() if len(w) > 2}
        hits = []
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                score = sum(w in line.lower() for w in words)
                if score:
                    hits.append((score, f"{path.relative_to(self.notes_dir)}:{number}: {line.strip()}"))
        if not hits:
            return Result(f"Nothing in your notes matches '{query}'.", info=True)
        best = [text for _, text in sorted(hits, key=lambda h: -h[0])[:6]]
        return Result("From your notes:\n" + "\n".join(best), info=True, data={"hits": best})
