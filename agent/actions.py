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
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from agent import discover, online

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
    """

    INFO_TOOLS = {"search_notes"}

    def __init__(self, settings, system=None, confirm=None, ask=None, choose=None, root="."):
        self.settings = settings
        self.system = system or System()
        self.confirm = confirm or (lambda question: False)  # defaults: never say yes, never answer
        self.ask = ask or (lambda question: "")
        self.choose = choose or (lambda question, options: None)
        self.root = Path(root)
        agent_cfg = settings.get("agent") or {}
        self.added_path = self.root / agent_cfg.get("added_file", "added.local.yaml")
        folders = agent_cfg.get("shortcut_folders")
        self.shortcut_folders = [Path(f) for f in folders] if folders is not None else discover.default_shortcut_folders()
        self.log_path = self.root / agent_cfg.get("log_file", "logs/actions.jsonl")
        self.notes_dir = self.root / agent_cfg.get("notes_folder", "teach")
        self.search_url = agent_cfg.get("search_url", "https://duckduckgo.com/?q={query}")
        self.timers = []

    # -- entry point -------------------------------------------------------------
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

        if target is None and kind != "site":  # 1. look in Start menu / Desktop shortcuts
            found = discover.find_shortcuts(name, self.shortcut_folders)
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
        """Save to added.local.yaml (kept apart from your hand-written config.local.yaml)."""
        table = KINDS[kind]
        self.settings[table][name] = target
        if self.system.dry_run:
            self.system.record("save", f"{table}: {name} = {target}")
            return
        data = {}
        if self.added_path.exists():
            data = yaml.safe_load(self.added_path.read_text(encoding="utf-8")) or {}
        data.setdefault(table, {})[name] = target
        header = ("# Added by the agent when you said 'add ...' or answered its questions.\n"
                  "# Safe to edit or delete. Kept out of git (*.local.yaml).\n")
        self.added_path.write_text(header + yaml.safe_dump(data, sort_keys=True, allow_unicode=True), encoding="utf-8")

    # -- the tools (names match agent/tools.py) ----------------------------------------
    def tool_run_mode(self, mode, **_):
        modes = self.settings["modes"]
        key = lookup(mode, modes)
        if not key:
            return self._not_listed("mode", mode, modes)
        self._launch(modes[key])
        return Result(f"Starting {key} mode.")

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
