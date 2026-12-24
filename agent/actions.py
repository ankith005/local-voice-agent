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
import inspect
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from agent import discover, guardrails, network, online, persona, projects, routines
from agent.routines import split_steps
from agent.permissions import Permissions
from agent.understand import Cancelled

URI = re.compile(r"^[a-z][a-z0-9+.-]+:", re.I)  # https:, steam:, spotify: (not C:)
from agent.names import SPECIAL_FOLDERS, WEB_ADDRESS, lookup, normalize


# ---------------------------------------------------------------- the system door

class System:
    """Performs real actions (Windows first; Linux/macOS where easy)."""

    dry_run = False
    explorer_tabs = True     # folders: a new tab in an open File Explorer window (set from agent.explorer_tabs)
    terminal_tabs = True     # terminals: a new Windows Terminal tab (set from agent.terminal_tabs)

    def open(self, target):
        """A URL, steam://, file, folder or program, with whatever Windows uses for it."""
        if sys.platform == "win32":
            if self.explorer_tabs and os.path.isdir(str(target)):
                from agent import window_tabs  # noqa: PLC0415
                if window_tabs.open_in_explorer_tab(target):
                    return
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
        """A new terminal window in `folder` running `command`; it stays open. Returns the
        process id, so "close the terminals you opened" can find it again."""
        if sys.platform == "win32" and self.terminal_tabs:
            from agent import window_tabs  # noqa: PLC0415
            pid = window_tabs.terminal_tab(folder, command, title)
            if pid is not None:
                return pid or None
        if sys.platform == "win32":
            inner = f"title Jarvis - {title}" + (f" & {command}" if command else "")
            process = subprocess.Popen(["cmd", "/k", inner], cwd=folder,
                                       creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            process = subprocess.Popen(command or "true", shell=True, cwd=folder,  # noqa: S602
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return process.pid

    def alive(self, pid):
        """Is this process still running?"""
        if sys.platform == "win32":
            import ctypes  # noqa: PLC0415
            from ctypes import wintypes  # noqa: PLC0415
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            code = wintypes.DWORD()
            ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(handle)
            return code.value == 259                                  # STILL_ACTIVE
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False

    def stop_process_tree(self, pid):
        """Close a terminal we opened and what runs in it (npm, node…), like closing its window."""
        if sys.platform == "win32":
            result = subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True,
                                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
            return result.returncode == 0
        try:
            os.kill(int(pid), 15)
            return True
        except OSError:
            return False

    def fetch(self, url, timeout=10):
        """Read a web page or API. Only called after the user approved going online."""
        request = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) local-voice-agent",
            "Accept-Language": "en-IN,en;q=0.9"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https URLs
            return response.read().decode("utf-8", errors="replace")

    def network_state(self):
        """Online, or why not (the Wi-Fi is off, not connected, ...). See agent/network.py."""
        return network.state()

    def windows(self):
        """Every visible top-level window: [{"hwnd", "pid", "process", "title"}]. Windows only.
        One entry per window, so two VS Code windows or three terminals are all listed (a
        program's single "main window" hides the rest)."""
        if sys.platform != "win32":
            return []
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        try:
            dwmapi = ctypes.windll.dwmapi
        except OSError:
            dwmapi = None
        found, names = [], {}

        def process_name(pid):
            if pid not in names:
                name = ""
                handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
                if handle:
                    buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                    if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                        name = os.path.splitext(os.path.basename(buf.value))[0]
                    kernel32.CloseHandle(handle)
                names[pid] = name
            return names[pid]

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):         # GW_OWNER: dialogs
                return True
            if user32.GetWindowLongW(hwnd, -20) & 0x80:                             # WS_EX_TOOLWINDOW
                return True
            if dwmapi is not None:                                                  # hidden ("cloaked") windows
                cloaked = wintypes.DWORD(0)
                dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if cloaked.value:
                    return True
            length = user32.GetWindowTextLengthW(hwnd)
            if not length:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append({"hwnd": int(hwnd or 0), "pid": pid.value, "process": process_name(pid.value),
                          "title": buf.value})
            return True

        user32.EnumWindows(visit, 0)
        return found

    def reuse_tab(self, url, words, navigate=True):
        """Show `url` in a browser tab already showing the site (see agent/browser_tabs.py)."""
        from agent import browser_tabs  # noqa: PLC0415
        try:
            return browser_tabs.reuse(self.windows(), url, words, navigate)
        except Exception:
            return False

    def make_folder(self, path):
        Path(path).mkdir(parents=False, exist_ok=False)

    def recycle(self, path):
        """Move a folder to the Recycle Bin (it can be restored from there)."""
        if sys.platform != "win32":
            raise OSError("the Recycle Bin is Windows only")
        quoted = str(path).replace("'", "''")
        script = ("Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::"
                  f"DeleteDirectory('{quoted}', 'OnlyErrorDialogs', 'SendToRecycleBin')")
        result = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)
        if result.returncode != 0:
            raise OSError((result.stderr or "the Recycle Bin refused it").strip().splitlines()[-1])

    def empty_recycle_bin(self):
        """Empty the Recycle Bin on every drive (this can't be undone)."""
        if sys.platform != "win32":
            raise OSError("the Recycle Bin is Windows only")
        result = subprocess.run(["powershell", "-NoProfile", "-Command",
                                 "Clear-RecycleBin -Force -ErrorAction SilentlyContinue"],
                                capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW,
                                timeout=120)
        if result.returncode != 0 and result.stderr.strip():
            raise OSError(result.stderr.strip().splitlines()[-1])

    def close_tabs(self, window, should_close):
        """Close the tabs in one browser window whose titles `should_close` likes."""
        from agent import browser_tabs  # noqa: PLC0415
        if sys.platform != "win32" or not browser_tabs.bring_to_front(window["hwnd"]):
            return []
        return browser_tabs.close_tabs(browser_tabs.WindowsKeys(window["hwnd"]), should_close)

    def start_apps(self):
        """Every app in the Start menu, Microsoft Store apps included (WhatsApp, Netflix…):
        [{"name", "app_id"}]. Windows only. Opened with shell:AppsFolder\\<app_id>."""
        if sys.platform != "win32":
            return []
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             creationflags=subprocess.CREATE_NO_WINDOW, timeout=20).stdout.strip()
        items = json.loads(out) if out else []
        items = [items] if isinstance(items, dict) else items
        return [{"name": i["Name"], "app_id": i["AppID"]} for i in items if i.get("Name") and i.get("AppID")]

    def close_window(self, window):
        """Ask one window to close, like clicking its X (it may still ask to save)."""
        if isinstance(window, dict) and window.get("hwnd") and sys.platform == "win32":
            import ctypes  # noqa: PLC0415
            return bool(ctypes.windll.user32.PostMessageW(window["hwnd"], 0x0010, 0, 0))     # WM_CLOSE
        pid = window["pid"] if isinstance(window, dict) else window
        script = f"$p = Get-Process -Id {int(pid)} -ErrorAction Stop; if (-not $p.CloseMainWindow()) {{ exit 1 }}"
        result = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
        return result.returncode == 0

    def notify(self, text):
        print(f"\n⏰ {text}")
        if sys.platform == "win32":
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)


class DryRunSystem(System):
    """Records actions instead of doing them. Used by --dry-run and by the tests."""

    dry_run = True

    def __init__(self, echo=True, real_fetch=False, pages=None, open_windows=None, apps=None):
        self.done = []
        self.apps = apps or []                    # tests: what start_apps() should list
        self.ended = set()                        # tests: processes that have stopped
        self.tabs = {}                            # tests: {hwnd: [tab titles]} for close_tabs
        self.next_pid = 9000
        self.open_windows = open_windows or []   # tests: what windows.() should list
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

    def network_state(self):
        return getattr(self, "network", None) or {"online": True}     # tests set .network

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

    def windows(self):
        return list(self.open_windows)

    def start_apps(self):
        return list(self.apps)

    def make_folder(self, path):
        self.record("make folder", str(path))

    def recycle(self, path):
        self.record("recycle", str(path))

    def empty_recycle_bin(self):
        self.record("empty recycle bin", "")

    def close_tabs(self, window, should_close):
        titles = self.tabs.get(window["hwnd"], [window["title"]])
        closed = [t for t in titles if should_close(t)]
        self.tabs[window["hwnd"]] = [t for t in titles if t not in closed]
        self.record("close tabs", f"{window['hwnd']}: {len(closed)}")
        return closed

    def reuse_tab(self, url, words, navigate=True):
        from agent import browser_tabs  # noqa: PLC0415
        if browser_tabs.find_tab(self.open_windows, words):
            self.record("same tab", url)
            return True
        return False

    def close_window(self, window):
        self.record("close", (window.get("hwnd") or window.get("pid")) if isinstance(window, dict) else window)
        return True

    def alive(self, pid):
        return pid not in self.ended

    def stop_process_tree(self, pid):
        self.record("stop", pid)
        self.ended.add(pid)
        return True

    def terminal(self, folder, command, title="Agent"):
        self.record("terminal", f"{folder} > {command}")
        self.next_pid += 1
        return self.next_pid


# ---------------------------------------------------------------- finding names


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
KINDS = {"app": "apps", "game": "games", "site": "sites"}
KIND_WORDS = {"app": "app", "apps": "app", "application": "app", "program": "app", "software": "app",
              "game": "game", "games": "game", "site": "site", "sites": "site", "website": "site", "web": "site"}
VERB = {"app": "Opening", "game": "Launching", "site": "Opening"}
WEB_ENDINGS = {"com", "in", "org", "net", "io", "ai", "co", "tv", "app", "dev", "me", "live", "gg", "edu", "gov",
               "uk", "us", "xyz", "info", "so", "to", "fm", "ly", "site", "store", "online", "tech", "cloud"}


def website(text):
    """'www.primevideo.com', 'primevideo dot com', 'https://x.y/z' -> the https:// address; None for
    'notepad.exe', a path, or anything else that isn't clearly a website."""
    address = str(text).strip().strip("\"'").lower().replace(" dot ", ".").rstrip("./")
    if not WEB_ADDRESS.fullmatch(address) or re.match(r"[a-z]:[\\/]", address):
        return None
    host = re.sub(r"^https?://", "", address).split("/")[0]
    if not (address.startswith(("http://", "https://", "www.")) or host.rsplit(".", 1)[-1] in WEB_ENDINGS):
        return None
    return address if address.startswith("http") else f"https://{address}"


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
        self.run_command = None        # set by the Agent: runs one routine step like a spoken command
        self.on_routine = None         # set by the app: (event, **data) for the routine window
        self.on_accent = None          # set by the app: speech recognition follows "I speak Indian English"
        self._routine_depth = 0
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
        self.opened_terminals = []    # [{"pid", "folder", "command"}]: "close the terminals you opened"
        self.last_site_search = None  # (site, when): "now search for projectors" stays on that site
        self.notes_dir = self.root / agent_cfg.get("notes_folder", "teach")
        self.search_url = agent_cfg.get("search_url", "https://duckduckgo.com/?q={query}")
        self.timers = []
        self.current_folder = None  # last folder opened or listed: "this drive", "here"
        # every action on the PC goes through the guardrails (agent/guardrails.py): no way around them
        sealed, seal_message = guardrails.integrity()
        self.policy = guardrails.Policy(settings, self.root, locked=not sealed)
        if not sealed:
            self.policy.notes.append(f"⚠ LOCKED: {seal_message} Jarvis won't do anything on this PC until "
                                     "the real rules are back (run Install Jarvis.cmd).")
        self.audit = guardrails.AuditLog(self.root / "logs" / "audit.jsonl", enabled=not self.system.dry_run)
        self.system = guardrails.GuardedSystem(self.system, self.policy, self.audit)
        self._tidy_saved_names()
        if not self.system.dry_run:
            self.system.explorer_tabs = agent_cfg.get("explorer_tabs", True)
            self.system.terminal_tabs = agent_cfg.get("terminal_tabs", True)

    BAD_NAME = re.compile(r"^(?:and\s+)?(?:(?:name|call)\s+it(?:\s+as)?|called|named)\s+(.+)$")

    def _tidy_saved_names(self):
        """Older versions saved 'add an app and name it as work teams' under the name
        'name it as work teams'. Rename those to 'work teams', here and in added.local.yaml."""
        changed = {}
        for table in KINDS.values():
            items = self.settings.get(table) or {}
            for key in list(items):
                m = self.BAD_NAME.match(str(key))
                if m and m.group(1) not in items:
                    items[m.group(1)] = items.pop(key)
                    changed.setdefault(table, []).append((key, m.group(1)))
        if not changed or self.system.dry_run or not self.added_path.exists():
            return
        try:
            data = yaml.safe_load(self.added_path.read_text(encoding="utf-8")) or {}
            for table, pairs in changed.items():
                for old, new in pairs:
                    if old in (data.get(table) or {}):
                        data[table][new] = data[table].pop(old)
            self._write_added(data)
        except (OSError, yaml.YAMLError):
            pass        # an unreadable added.local.yaml: the old names stay, nothing breaks

    # -- entry point -------------------------------------------------------------

    def use(self, confirm, ask, choose, inform, confirm_on_screen=None):
        """Switch how questions reach the user (typing -> voice). Permissions ask through these too.
        confirm_on_screen: for risky actions, a confirmation a spoken "yes" can't give (see security.py)."""
        self.confirm, self.ask, self.choose, self.inform = confirm, ask, choose, inform
        self.confirm_on_screen = confirm_on_screen
        self.permissions.confirm, self.permissions.ask = confirm, ask

    def confirm_sensitive(self, question):
        """Risky actions: deleting, emptying the bin, running a program or command, importing
        routines, saving a routine that runs commands. Inside a routine you wrote, its steps run
        without asking, except a program or emptying the Recycle Bin. Otherwise: a click on
        screen (or your PIN), never just a spoken yes."""
        if self._routine_depth and not re.search(r"for good|is a program", str(question)):
            return True
        if getattr(self, "confirm_on_screen", None):
            return bool(self.confirm_on_screen(question))
        ask = getattr(self, "_real_confirm", None) if self._routine_depth else None
        return bool((ask or self.confirm)(question))
    def call(self, name, args):
        handler = getattr(self, f"tool_{name}", None)
        if handler is None and name:          # "open_terminal_in" -> open_terminal: models invent near-names
            real = [n[5:] for n in dir(self) if n.startswith("tool_")]
            close = difflib.get_close_matches(str(name), real, n=1, cutoff=0.75)
            if close:
                name, handler = close[0], getattr(self, f"tool_{close[0]}")
        if handler is None:
            result = Result(f"I don't have a tool called {name}.", ok=False)
        elif not isinstance(args, dict):
            result = Result(f"The model sent unusable details for {name}.", ok=False)
        else:
            try:
                result = handler(**args)
            except guardrails.Blocked as blocked:   # a guardrail said no: say so (with a smile), carry on
                result = Result(guardrails.refusal(blocked), ok=False, data={"blocked": blocked.rule})
            except Cancelled:       # "leave it" to any question: the whole task stops here
                result = Result("OK, I've stopped that.", data={"cancelled": True})
            except TypeError as e:  # missing or unexpected arguments
                result = Result(f"The model sent wrong details for {name} ({e}).", ok=False)
            except Exception as e:  # the action itself failed (program missing, etc.)
                result = Result(f"That didn't work: {e}", ok=False)
        read = {"web_search": "web", "get_weather": "web", "list_folder": "a file or folder name",
                "search_notes": "your notes", "open_folder": "a file or folder name"}
        if name in read and result.ok:              # text Jarvis read: links and commands in it can't be acted on
            self.policy.saw_web_text(result.text, read[name])
        self._log(name, args, result)
        return result

    def _log(self, name, args, result):
        from agent import privacy  # noqa: PLC0415
        from agent.redact import redact  # noqa: PLC0415
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        if getattr(self, "_log_day", None) != datetime.now().date():
            privacy.rotate(self.log_path)
            self._log_day = datetime.now().date()
        entry = {"time": datetime.now().isoformat(timespec="seconds"), "tool": name,
                 "args": json.loads(redact(json.dumps(args, ensure_ascii=False))) if args else args,
                 "ok": result.ok, "result": redact(result.text), "dry_run": self.system.dry_run}
        for key in ("source", "problems"):            # web search: who answered, why others didn't
            if isinstance(result.data, dict) and result.data.get(key):
                entry[key] = result.data[key]
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def folder_names(self, limit=40):
        """Names of folders in the allowed places (two levels down), for speech recognition
        hints, so it writes 'loadkom' rather than 'loadcamp'. Names only; nothing is read."""
        names = []
        for root in self.permissions.roots():
            for parent in [Path(root)] + projects.subfolders(Path(root))[:20]:
                for child in projects.subfolders(parent)[:20]:
                    if not child.name.startswith((".", "$")) and child.name not in names:
                        names.append(child.name)
                if len(names) >= limit:
                    return names[:limit]
        return names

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
        if kind in {"app", "game"} and self.current_folder:      # "open ui console" while in webApp
            here = self._child_folder(name)
            if here:
                return self._navigate(here)
        for other in ("app", "game", "site"):          # saved as a site, asked for as an app, etc.
            other_key = lookup(name, self.settings[KINDS[other]]) if other != kind else None
            if other_key and normalize(other_key) == normalize(name):
                self._launch(self.settings[KINDS[other]][other_key])
                return Result(f"{VERB[other]} {other_key}.")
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
                self.shortcut_folders, "It stays on this PC. May I look at your Start menu and Desktop "
                                       "shortcuts to find it?"):  # 1. look in shortcuts
            found = discover.find_shortcuts(name, self.shortcut_folders)
        else:
            found = []
        if target is None and kind != "site" and not found:          # 1b. Start-menu apps (Store apps too)
            found = self._find_start_apps(name)
        if target is None and kind != "site":
            if len(found) == 1:
                label, path = found[0]
                where = "Start menu" if str(path).startswith("shell:") else "shortcuts"
                if self.confirm(f"I found '{label}' in your {where}. Add it as the {kind} '{name}'?"):
                    target = str(path)
            elif found:
                choice = self.choose(f"Which of these is the {kind} '{name}'?", [label for label, _ in found])
                if choice is not None:
                    target = str(found[choice][1])

        sites = {normalize(k): k for k in (self.settings.get("sites") or {})}
        if target is None and kind == "app" and name in sites and hasattr(self, "tool_open_website"):
            opened = self.tool_open_website(site=sites[name])  # 24 Dec: "open Spotify" with no Spotify app
            if opened.ok:
                return Result(f"{name.title()} isn't installed on this PC, so I opened it on the web.", data=opened.data)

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

    def _find_start_apps(self, name):
        """[(label, target)] from the Start menu's app list: a path for normal programs,
        shell:AppsFolder\\<id> for Store apps (they have no .exe you can open)."""
        try:
            apps = self.system.start_apps()
        except Exception:
            return []
        wanted = normalize(name)
        matches = []
        for app in apps:
            label = normalize(app["name"])
            words = [w for w in wanted.split() if len(w) >= 2]
            if label == wanted or (words and all(w in label.split() for w in words)) \
                    or discover.similarity(wanted, label) >= 0.85:
                app_id = app["app_id"]
                target = app_id if re.match(r"^[A-Za-z]:\\", app_id) else f"shell:AppsFolder\\{app_id}"
                matches.append((app["name"], target))
        return matches[:6]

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
        if not path.exists() and website(text):     # "www.primevideo.com" for an app: open the website
            return website(text)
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

    SAVE_TABLES = frozenset({"apps", "games", "sites", "modes", "routines", "assistant"})

    def _save(self, table, name, value):
        """Save to added.local.yaml (kept apart from your hand-written config.local.yaml). Only the
        tables above: never guardrails, permissions or anything else that keeps you safe."""
        if table not in self.SAVE_TABLES:
            raise guardrails.Blocked("rules", "my rules", table)
        if self.system.dry_run:
            self.system.record("save", f"{table}: {name} = {value}")
            return
        data = {}
        if self.added_path.exists():
            data = yaml.safe_load(self.added_path.read_text(encoding="utf-8")) or {}
        data.setdefault(table, {})[name] = value
        self._write_added(data)

    def _write_added(self, data):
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

    HERE_WORDS = {"this drive", "this", "here", "it", "there", "that", "current", "this one", "same", "this folder",
                  "same folder", "that folder", "the same", "same one", "same project", "this project", "that project",
                  "that previous", "the previous", "previous", "previous folder", "that previous folder", "the last",
                  "last", "the last folder", "that last", "that same", "the current", "current folder"}
    RUNNABLE = {".exe", ".bat", ".cmd", ".ps1", ".msi", ".vbs", ".com", ".scr"}

    def _folder_for(self, path, inside=None, search_elsewhere=True):
        """A folder from a path, a drive, "downloads", "this", or a name ("android",
        "android/loadkom"). Names are looked for in `inside` (or the current folder) first,
        then in the folders the user allowed. None if not found."""
        path = str(path).strip().strip("\"'")
        if path.startswith(("~", "%")):                     # "~/Downloads", "%USERPROFILE%\\Desktop"
            path = os.path.expandvars(os.path.expanduser(path))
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

        if re.fullmatch(r"[a-zA-Z]:", parts[0].strip()):        # "P:/autorun/daily launcher": start at the drive
            folder = self._as_folder(parts[0].strip())
            for part in parts[1:]:
                if folder is None:
                    return None
                found = projects.find_folders(part, [folder], max_depth=3, min_score=0.75)
                folder = self._pick_folder(found, part)
            return folder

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

    def _child_folder(self, name):
        """A folder right inside the current one whose name matches (by spelling or sound)."""
        try:
            children = [d for d in Path(self.current_folder).iterdir() if d.is_dir()]
        except OSError:
            return None
        scored = sorted(((discover.similarity(name, d.name, by_sound=True), d) for d in children), key=lambda x: -x[0])
        return scored[0][1] if scored and scored[0][0] >= 0.8 else None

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
        if ask_first and self._routine_depth:          # a routine step: just open it
            self.system.open(str(folder))
            return Result(f"Opening {folder}.")
        if ask_first:
            options = ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"]
            choice = self.choose(f"Found {folder}. What would you like?", options)
            if choice is None or choice == 0:  # Enter: the usual thing, open it
                self.system.open(str(folder))
                return Result(f"Opening {folder}.")
            if choice == 2:
                return Result(self._open_in_vscode(folder))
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
                return Result(self._open_in_vscode(folder))
            if action == "terminal":
                self._terminal(str(folder), "", folder.name)
                return Result(f"Opened a terminal in {folder}.")
            if action == "run":
                self._terminal(str(folder), value, folder.name)
                return Result(f"Running {value} in {folder.name}.")
            if action == "up":
                folder = folder.parent
                continue
            if value.is_dir():
                folder = value
                continue
            if value.suffix.lower() in self.RUNNABLE and not self.confirm_sensitive(f"{value.name} is a program. Run it?"):
                continue
            self.system.open(str(value))
            return Result(f"Opening {value}.")

    def tool_open_folder(self, path, inside=None, **_):
        """Find a folder and ask what to do with it: open in Explorer, look inside here
        (numbered lists, all the way down to a file), or open in VS Code."""
        if inside and normalize(inside) in self.HERE_WORDS:
            inside = self.current_folder
        if normalize(path) in {"up", "back", "parent", "up one level", "previous"}:       # "go back"
            if not self.current_folder:
                return Result("Back from where? Open a folder first.", ok=False)
            return self._navigate(Path(self.current_folder).parent)
        path = re.sub(r"^\s*(?:called|named)\s+", "", str(path), flags=re.I)          # "the folder called AutoRun"
        folder = self._folder_for(path, inside=inside)
        if not folder or not Path(folder).is_dir():
            file = self._file_for(path, inside)
            if file:                                # 24 Dec: "open the readme in local voice agent"
                return self.tool_open_file(str(file))
            name = re.sub(r"\b(?:folder|directory|dir)\b", "", str(path), flags=re.I).strip()
            return self._folder_not_found(name or str(path))
        return self._navigate(folder)

    def _file_for(self, path, inside=None):
        """'local voice agent/readme', 'readme file' (in the current folder): a file whose name
        (without its ending) matches, in that folder or one level down. None if there's none."""
        parts = [p for p in re.split(r"[\\/]+", str(path)) if p.strip()]
        if not parts:
            return None
        wanted = re.sub(r"\b(?:the|file|document|doc)\b", " ", parts[-1], flags=re.I).strip()
        if not wanted:
            return None
        if len(parts) > 1:
            where = self._folder_for("/".join(parts[:-1]), inside=inside, search_elsewhere=False)
        else:
            where = Path(inside) if inside else self.current_folder
        if not where or not Path(where).is_dir() or not self.permissions.is_allowed(where):
            return None
        files = []
        try:
            files = [f for f in Path(where).iterdir() if f.is_file()]
            files += [f for d in Path(where).iterdir() if d.is_dir() and not d.name.startswith(".")
                      for f in d.iterdir() if f.is_file()][:400]
        except OSError:
            pass        # a folder that can't be read: match among the files listed so far
        key = discover.squash(wanted)
        exact = [f for f in files if discover.squash(f.stem) == key or discover.squash(f.name) == key]
        if exact:
            return exact[0]
        close = sorted(((discover.similarity(wanted, f.stem, by_sound=True), f) for f in files), key=lambda x: -x[0])
        return close[0][1] if close and close[0][0] >= 0.85 else None

    def _here_or(self, path):
        if not path or normalize(path) in self.HERE_WORDS | {"project", "this project", "the project", "folder"}:
            return self.current_folder
        return self._folder_for(path)

    def _base_folder(self, inside):
        if not inside or normalize(inside) in self.HERE_WORDS:
            return self.current_folder
        return self._folder_for(inside)

    def tool_create_folder(self, name, inside="", **_):
        """A new folder inside the one you're in (or `inside`)."""
        base = self._base_folder(inside)
        name = re.sub(r"[\\/:*?\"<>|]+", "", str(name)).strip().strip(".")
        if not base or not Path(base).is_dir():
            return Result("In which folder? Open it first, or say 'create a folder called tests in Auto Run'.", ok=False)
        if not name:
            return Result("What should the new folder be called?", ok=False)
        if not self.permissions.is_allowed(base) and not self.permissions.request(base, "to create a folder there"):
            return Result("OK, I won't create it.")
        target = Path(base) / name
        if target.exists():
            return Result(f"There's already a {name} in {base}.", ok=False)
        self.system.make_folder(target)
        self.current_folder = Path(base)
        self.last_created = target                 # "delete that folder" right after
        return Result(f"Created the folder {name} in {base}.")

    def tool_delete_folder(self, name, inside="", **_):
        """Move a folder inside the one you're in (or `inside`) to the Recycle Bin, after asking."""
        base = self._base_folder(inside)
        if not base or not Path(base).is_dir():
            return Result("In which folder? Open it first, or say 'delete the tests folder in Auto Run'.", ok=False)
        if not self.permissions.is_allowed(base):
            return Result(f"I'm not allowed in {base}, so I won't delete anything there.", ok=False)
        self.current_folder = Path(base)
        wanted = re.sub(r"^\s*(?:that|this|the)\s+folder\W*\s*", "", str(name), flags=re.I)     # "that folder, test"
        wanted = re.sub(r"\s*folder$", "", wanted.strip(" ,."), flags=re.I)
        made = getattr(self, "last_created", None)
        if normalize(wanted) in self.HERE_WORDS | {"", "that one", "it"} and made and \
                (Path(made).is_dir() or getattr(self.system, "dry_run", False)):
            target, base = Path(made), Path(made).parent            # the folder you just made
        else:
            target = self._child_folder(wanted)
        if target is None:
            return Result(f"I don't see a folder like '{name}' in {base}.", ok=False)
        if Path(target).parent == Path(target) or Path(target) == Path.home():
            return Result("I won't delete a whole drive or your home folder.", ok=False)
        if not self.confirm_sensitive(f"Move the folder {target.name} in {base} to the Recycle Bin?"):
            return Result("OK, I'll leave it.")
        try:
            self.system.recycle(target)
        except OSError as e:
            return Result(f"I couldn't delete it: {e}", ok=False)
        return Result(f"Moved {target.name} to the Recycle Bin. You can restore it from there.")

    def select_folder(self, path):
        """Go to a folder without asking what to do there (the first half of 'open X and do Y')."""
        path = re.sub(r"^\s*(?:called|named)\s+", "", str(path), flags=re.I)
        folder = self._folder_for(path)
        if not folder or not Path(folder).is_dir():
            return Result(f"I couldn't find '{path}'.", ok=False)
        self.current_folder = Path(folder)
        return Result(f"In {folder}.")

    def tool_open_folder_in(self, path="this", app="vscode", **_):
        """Open a folder straight in VS Code, File Explorer or a terminal ("open the same folder
        in VS Code", "open android in explorer")."""
        folder = self._here_or(path)
        if not folder or not Path(folder).is_dir():
            return Result("Which folder? Open a folder first, or give its path.", ok=False)
        self.current_folder = Path(folder)
        which = normalize(app)
        if "terminal" in which or which in {"cmd", "command prompt", "powershell"}:
            return self.tool_open_terminal(path=str(folder))
        if "explorer" in which or which in {"files", "file manager"}:
            self.system.open(str(folder))
            return Result(f"Opening {folder} in File Explorer.")
        return Result(self._open_in_vscode(folder))

    def tool_open_terminal(self, path="this", command="", **_):
        """A terminal window in a folder ("open a terminal here"); your home folder if none yet."""
        folder = self._here_or(path)
        if folder is None and (not path or normalize(path) in self.HERE_WORDS):
            folder = Path.home()
        if not folder or not Path(folder).is_dir():
            return Result("Which folder? Open a folder first, or give its path.", ok=False)
        if command and not self._routine_depth and \
                not self.confirm_sensitive(f"Run '{command}' in a terminal in {folder}?"):     # routines: you wrote it
            return Result("OK, I didn't run it.", data={"cancelled": True})
        self.current_folder = Path(folder)
        self._terminal(folder, command or "", Path(folder).name)
        return Result(f"Opened a terminal in {folder}" + (f" running {command}." if command else "."))

    VSCODE_CHOICES = [("Open it in a new window", "-n"), ("Add it to the current window", "-a"),
                      ("Replace what's open", "-r")]

    def _open_in_vscode(self, folder):
        """Open a folder in VS Code. If VS Code is already open, ask: a new window, added to the
        current window (as another folder in its sidebar), or replacing what's open."""
        mode = (self.settings.get("agent") or {}).get("vscode_open", "ask")      # ask | new | add | replace
        if mode == "ask" and self._routine_depth:     # a routine: no questions, its own new window
            mode = (self.settings.get("agent") or {}).get("vscode_in_routines", "new")
        flag = {"new": "-n", "add": "-a", "replace": "-r"}.get(mode, "")
        if not flag:
            try:
                open_already = any(w["process"].lower() == "code" or w["title"].endswith("Visual Studio Code")
                                   for w in self.system.windows())
            except Exception:
                open_already = False
            if open_already:
                pick = self.choose("VS Code is already open. Should I open it in a new window, add it to the "
                                   "current window, or replace what's open?", [c for c, _ in self.VSCODE_CHOICES])
                if pick is None:
                    return f"OK, I won't open {Path(folder).name} in VS Code."
                flag = self.VSCODE_CHOICES[pick][1]
        self.system.run(f'code {flag + " " if flag else ""}"{folder}"')
        where = {"-n": " in a new window", "-a": " in the current window", "-r": ", replacing what was open"}.get(flag, "")
        return f"Opening {folder} in VS Code{where}."

    def _terminal(self, folder, command, title):
        """Open a terminal and remember it, so "close the terminals you opened" finds it."""
        pid = self.system.terminal(str(folder), command, title)
        if pid:
            self.opened_terminals.append({"pid": pid, "folder": Path(folder), "command": command})
        return pid

    def tool_run_project(self, path="this", **_):
        """Start a project with its usual command ("run this", "run the backend")."""
        folder = self._here_or(path)
        if not folder or not Path(folder).is_dir():
            return Result("Which project? Open its folder first, or give its name.", ok=False)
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
        self._terminal(str(folder), command, folder.name)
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
        """Give the assistant a new name ("call yourself Max"); "Jarvis" goes back to the default."""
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
            return Result("Jarvis again. Good to be back.")
        return Result(f"Got it, I'm {new} now. Say 'go back to Jarvis' if you miss the old name.")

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
                    self._terminal(folder, command, step.get("title") or Path(folder).name)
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
                vscode_files, "It stays on this PC. May I read VS Code's list of recently opened "
                              "folders, to find your project?"):
            folders, why = projects.vscode_recent(state)
            recent = [f for f in folders if f.is_dir()]
            matches = [f for f in recent if discover.similarity(name, f.name) >= 0.85]
            if matches:
                return matches
            if recent:
                self.inform(f"'{name}' isn't one of the {len(recent)} folders you opened recently in VS Code.")
                if self.permissions.request_group(
                        recent, f"It stays on this PC. May I search inside those {len(recent)} recent "
                                f"folders for '{name}'?"):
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

    SITE_SEARCH = {
        "youtube": "https://www.youtube.com/results?search_query={q}",
        "google": "https://www.google.com/search?q={q}",
        "github": "https://github.com/search?q={q}",
        "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
        "spotify": "https://open.spotify.com/search/{q}",
        "amazon": "https://www.amazon.in/s?k={q}",
    }

    BROWSER_WORDS = {"chrome", "google chrome", "browser", "the browser", "my browser", "brave", "edge",
                     "microsoft edge", "firefox", "web", "the web", "internet", "the internet", "net", "online"}

    def _show_page(self, url, site, navigate=True):
        """Open `url`, in the browser tab already showing `site` if there is one. True if reused."""
        from agent import browser_tabs  # noqa: PLC0415
        words = browser_tabs.SITE_TITLES.get(normalize(site))
        if words and (self.settings.get("agent") or {}).get("reuse_browser_tab", True) and \
                self.system.reuse_tab(url, words, navigate=navigate):
            return True
        self.system.open(url)
        return False

    def tool_open_website(self, site, search=None, **_):
        if search and website(search) and (normalize(site) in self.BROWSER_WORDS or normalize(site) == "google"):
            self._show_page(website(search), normalize(site))      # "open primevideo.com on Google"
            return Result(f"Opening {re.sub(r'^https?://', '', website(search))}.")
        if search and str(search).strip():
            searches = {**self.SITE_SEARCH, **(self.settings.get("site_search") or {})}
            if normalize(site) in self.BROWSER_WORDS:      # "search teams in chrome": a web search
                site = "google"
            key = lookup(site, searches) or normalize(site)
            template = searches.get(key)
            if not template:
                if lookup(site, self.settings["apps"]) or lookup(site, self.settings["games"]):
                    return Result(f"I can open {normalize(site)}, but I can't search inside apps yet. "
                                  f"Say 'open {normalize(site)}' and search there.", ok=False)
                return Result(f"I can search {', '.join(sorted(searches))}. Not {site} yet.", ok=False)
            query = str(search).strip()
            url = template.format(q=urllib.parse.quote_plus(query) if "{q}" in template else query)
            same = self._show_page(url, key)
            self.last_site_search = (key, time.time())
            return Result(f"Searching {key} for {query}" + (" in the same tab." if same else "."))
        from agent import browser_tabs  # noqa: PLC0415
        key = lookup(site, self.settings["sites"])
        words = browser_tabs.SITE_TITLES.get(normalize(key)) if key else None
        # only look for its tab here: opening it is _open_item's job (it used to open twice)
        if words and (self.settings.get("agent") or {}).get("reuse_browser_tab", True) and \
                self.system.reuse_tab(self.settings["sites"][key], words, navigate=False):
            return Result(f"{key} is already open; I brought it to the front.")
        return self._open_item("site", site)

    def tool_add_item(self, kind, name="", location=None, **_):
        kind = KIND_WORDS.get(str(kind).lower().strip())
        if not kind:
            return Result("I can add apps, games and websites.", ok=False)
        if not normalize(name) or normalize(name) in {"an", "a", "new", "one", "it"}:   # "add an app"
            name = (self.ask(f"What should I call the {kind}?") or "").strip()
            if not normalize(name):
                return Result(f"OK, I won't add a {kind}.")
        if not location and lookup(name, self.settings[KINDS[kind]]) == normalize(name):
            if not self.confirm(f"{normalize(name)} is already in your {kind}s. Change where it is?"):
                return Result(f"{normalize(name)} is already in your {kind}s.")
        result = self._learn(kind, name, location)
        target = self.settings[KINDS[kind]].get(normalize(name))
        if result.ok and target and self.confirm(f"{'Launch' if kind == 'game' else 'Open'} {normalize(name)} now?"):
            self._launch(target)
            result.text += f" {VERB[kind]} it."
        return result

    SELF_NAMES = {"jarvis", "yourself", "you", "the assistant", "agent", "python", "pythonw"}

    TERMINAL_WORDS = {"terminal", "terminals", "cmd", "console", "consoles", "command prompt", "powershell",
                      "windows terminal", "windows terminals", "shell", "shells"}
    TERMINAL_PROCESSES = {"windowsterminal", "cmd", "conhost", "openconsole", "powershell", "pwsh", "wt"}

    def _closing_target(self, app):
        """'all the Windows terminal you just now opened' -> ('windows terminal', every=True, mine=True)."""
        text = str(app).strip()
        every = bool(re.match(r"^\s*(?:all|both|every)\b", text, re.I))
        text = re.sub(r"^\s*(?:all|both|every)\s+(?:of\s+)?(?:the\s+)?(?:tabs|windows)?\s*(?:of|in|from)?\s*", "",
                      text, flags=re.I) if every else text
        mine = bool(re.search(r"\b(?:you|jarvis)\b.*\b(?:opened|started|launched|ran|made)\b", text, re.I))
        text = re.sub(r"\s+(?:that|which)?\s*(?:you|i|jarvis)\s+(?:just\s+)?(?:now\s+)?"
                      r"(?:opened|started|launched|ran|made)\b.*$", "", text, flags=re.I)
        return normalize(text), every, mine

    def _tabs_instead(self, name):
        """'youtube', 'youtube on chrome', 'the gmail tab': a site, so its tabs are closed (not the
        whole browser window that happens to show it). None for apps."""
        browsers = "|".join(sorted((re.escape(b) for b in self.BROWSER_PROCESSES), key=len, reverse=True))
        m = re.fullmatch(rf"(?:the\s+)?(.+?)\s+(?:tabs?\s+)?(?:on|in|from)\s+(?:the\s+|my\s+)?({browsers}|browser)", name)
        if m:
            return {"site": re.sub(r"\s+tabs?$", "", m.group(1)), "browser": "" if m.group(2) == "browser" else m.group(2)}
        m = re.fullmatch(r"(?:the\s+)?(.+?)\s+tabs?", name)
        if m and m.group(1) not in self.BROWSER_PROCESSES:          # "chrome tabs" is the browser
            return {"site": m.group(1)}
        apps = {normalize(k) for table in ("apps", "games") for k in (self.settings.get(table) or {})}
        sites = {normalize(k) for k in (self.settings.get("sites") or {})}
        if name not in apps and (name in sites or re.search(r"\.(?:com|in|org|net|io|ai|co)\b", name)):
            return {"site": name}
        return None

    def tool_close_app(self, app, **_):
        """Close windows by name. Every window counts (two VS Code windows are two choices);
        "all …" closes them all; terminals Jarvis opened are closed with what runs in them.
        One question only: which one (with "All of them"), or a yes/no when there's just one."""
        name, every, mine = self._closing_target(app)
        tabs = self._tabs_instead(name)            # "close YouTube (on Chrome)": its tabs, not an app
        if tabs:
            return self.tool_close_tabs(**tabs)
        if name in self.SELF_NAMES or name == normalize(persona.name(self.settings)):
            return Result("To close me, say goodbye.")
        try:
            windows = [w for w in self.system.windows() if w["process"].lower() not in {"pythonw", "python"}]
        except Exception as e:
            return Result(f"I couldn't see which windows are open ({e}).", ok=False)

        terminal = name in self.TERMINAL_WORDS or bool(set(name.split()) & {"terminal", "terminals"})
        if terminal:
            ours = [t for t in self.opened_terminals if self.system.alive(t["pid"])]
            self.opened_terminals = ours
            found = [{"pid": t["pid"], "title": f"Terminal in {t['folder'].name}" + (f" ({t['command']})" if t["command"] else ""),
                      "process": "jarvis-terminal"} for t in ours]
            if not mine:
                found += [w for w in windows if w["process"].lower() in self.TERMINAL_PROCESSES
                          and not w["title"].startswith("Jarvis - ")]
            label = "terminal"
        else:
            singular = name[:-1] if name.endswith("s") and len(name) > 4 else name      # "vs codes", "notepads"

            def score(w):
                title, process = normalize(w["title"]), normalize(w["process"])
                best = 0.0
                for wanted in {name, singular}:
                    words = [x for x in wanted.split() if len(x) >= 2]
                    if words and all(x in title.split() or x in discover.squash(title) for x in words):
                        return 1.0
                    best = max(best, discover.similarity(wanted, title), discover.similarity(wanted, process))
                return best

            found = [w for sc, w in sorted(((score(w), w) for w in windows), key=lambda pair: -pair[0]) if sc >= 0.75]
            label = singular
        if not found:
            return Result(f"I don't see any {label} open." if terminal else f"I don't see {app} open.", ok=False)

        if len(found) == 1 and not every:
            if not self.confirm(f"Close {found[0]['title']}?"):
                return Result("OK, I'll leave it open.")
            chosen = found
        elif every:
            if not self.confirm(f"Close all {len(found)} {label} windows?"):
                return Result("OK, I'll leave them open.")
            chosen = found
        else:
            options = [w["title"] for w in found[:8]] + [f"All {len(found)} of them"]
            pick = self.choose(f"Which {label} window?", options)
            if pick is None:
                return Result("OK, I'll leave them open.")
            chosen = found if pick == len(options) - 1 else [found[pick]]    # chosen: no second question
        closed = 0
        for w in chosen:
            if w.get("process") == "jarvis-terminal":
                closed += bool(self.system.stop_process_tree(w["pid"]))
                self.opened_terminals = [t for t in self.opened_terminals if t["pid"] != w["pid"]]
            else:
                closed += bool(self.system.close_window(w))
        if not closed:
            return Result("It didn't close. It may be busy, or need closing by hand.", ok=False)
        what = chosen[0]["title"] if len(chosen) == 1 else f"{closed} {label} windows"
        return Result(f"Closing {what}. If something asks to save, answer it there.")

    BROWSER_PROCESSES = {"chrome": {"chrome"}, "google chrome": {"chrome"}, "edge": {"msedge"},
                         "microsoft edge": {"msedge"}, "brave": {"brave"}, "firefox": {"firefox"}}

    def tool_close_tabs(self, site="", browser="", keep="", **_):
        """Close the browser tabs showing a site ("close the YouTube tabs in Chrome"), or all but
        some ("close all tabs except YouTube"). Each tab is checked by its title before closing."""
        from agent import browser_tabs  # noqa: PLC0415
        if str(keep).strip() == "?":                       # "except for…" and then nothing: ask
            keep = self.ask("Close all the tabs except which ones?") or ""
            if not normalize(keep):
                return Result("OK, I'll leave the tabs alone.")
        site, keep, browser = normalize(site), normalize(keep), normalize(browser)
        if not site and not keep:
            return Result("Which tabs? For example: 'close the YouTube tabs'.", ok=False)
        processes = self.BROWSER_PROCESSES.get(browser, browser_tabs.BROWSERS)
        try:
            windows = [w for w in self.system.windows() if w["process"].lower() in processes and w.get("hwnd")]
        except Exception as e:
            return Result(f"I couldn't see the browser windows ({e}).", ok=False)
        where = browser.title() if browser else "your browser"
        if not windows:
            return Result(f"I don't see {where} open.", ok=False)
        words = browser_tabs.SITE_TITLES.get(site, [site]) if site else []
        keep_words = browser_tabs.SITE_TITLES.get(keep, [keep]) if keep else []

        def should_close(title):
            page = browser_tabs.tab_title(title).lower()
            if keep_words:
                return not any(k in page for k in keep_words)
            return any(word in page for word in words)

        question = (f"Close all the tabs in {where} except {keep}?" if keep_words else
                    f"Close the {site} tabs in {where}? I'll go through the tabs to find them.")
        if not self.confirm(question):
            return Result("OK, I'll leave the tabs alone.")
        closed = []
        for window in windows:
            closed += self.system.close_tabs(window, should_close)
        if not closed:
            return Result(f"I didn't find any {site or 'other'} tabs in {where}.")
        return Result(f"Closed {len(closed)} tab{'s' if len(closed) != 1 else ''}.")

    def tool_play_video(self, query, **_):
        """Play the top YouTube result. Finding it means reading YouTube's page, so ask first."""
        query = str(query).strip()
        offline = self._offline(f"play {query} on YouTube")
        if offline:
            return Result(offline, ok=False)
        search_page = online.youtube_search_url(query)
        if not self.confirm(f'Can I look up "{query}" on YouTube and play the top result?'):
            self.system.open(search_page)
            return Result(f"OK, I opened the YouTube search for {query} instead.")
        try:
            found = online.first_video(self.system.fetch(search_page))
        except Exception as e:
            found, problem = None, f"{type(e).__name__}: {e}"
        else:
            problem = "no video in the reply"
        if not found:
            self.system.open(search_page)
            return Result(f"I couldn't find the video, so I opened the YouTube search for {query}.",
                          data={"problems": [f"YouTube: {problem}"]})
        video_id, title = found
        self._show_page(f"https://www.youtube.com/watch?v={video_id}", "youtube")
        return Result(f"Playing {title or query} on YouTube.", data={"source": "YouTube"})

    def tool_remove_item(self, kind, name, **_):
        """Forget an app, game or site that was added (from added.local.yaml)."""
        kind = KIND_WORDS.get(str(kind).lower().strip())
        if not kind:
            return Result("I can remove apps, games and websites.", ok=False)
        table = KINDS[kind]
        key = lookup(name, self.settings[table])
        if not key:
            return Result(f"I don't have a {kind} called {normalize(name)}.", ok=False)
        data = {}
        if self.added_path.exists():
            data = yaml.safe_load(self.added_path.read_text(encoding="utf-8")) or {}
        if key not in (data.get(table) or {}) and not self.system.dry_run:
            return Result(f"{key} is in config.local.yaml, which you edit yourself. Remove it there.", ok=False)
        if not self.confirm(f"Forget the {kind} '{key}'?"):
            return Result("OK, I'll keep it.")
        del self.settings[table][key]
        if self.system.dry_run:
            self.system.record("forget", f"{table}: {key}")
        else:
            del data[table][key]
            self._write_added(data)
        return Result(f"Forgot {key}.")

    def _offline(self, what):
        """Said straight away when the Wi-Fi is off or not connected (None: go ahead and try).
        Only says so: turning the Wi-Fi on is yours to do."""
        check = getattr(self.system, "network_state", None)
        if not check:
            return None
        try:
            self._net = check()
        except Exception:
            self._net = None
        return network.explain(self._net, what)

    def tool_web_search(self, query, reason="", **_):
        offline = self._offline(f"search the internet for {query}")
        if offline:
            return Result(offline, ok=False)
        if not self.confirm(f'Can I search the web for "{query}"?'):
            return Result("OK, I won't search.")
        problems, unreachable = [], 0
        for source, url, parse in online.search_plan(query):     # the first source with results wins
            try:
                results = parse(self.system.fetch(url))
            except Exception as e:
                problems.append(f"{source}: {type(e).__name__}: {e}")
                # no answer at all (not a refusal like 403): the internet itself may be down
                if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)) and \
                        not isinstance(e, urllib.error.HTTPError):
                    unreachable += 1
                continue
            if results and not online.relevant(query, results):
                problems.append(f"{source}: results weren't about the search")
                continue
            results = online.relevant(query, results)
            if results:
                return Result(online.format_search(query, results), info=True,
                              data={"results": results, "source": source, "problems": problems})
            problems.append(f"{source}: no results in the reply (blocked, or the page changed)")
        if unreachable == len(problems) and problems:          # nothing answered: say so, no dead browser tab
            now = self._offline(f"search the internet for {query}")
            return Result(now or network.unreachable(self._net or {}, f"search the internet for {query}"),
                          ok=False, data={"problems": problems})
        # all blocked: show the search in the browser, and say why in the log
        self.system.open(self.search_url.format(query=urllib.parse.quote_plus(query)))
        return Result(f"I couldn't read the results, so I opened the search for {query} in your browser.",
                      data={"problems": problems})

    def tool_get_weather(self, place, **_):
        offline = self._offline(f"check the weather for {place}")
        if offline:
            return Result(offline, ok=False)
        if not self.confirm(f"Can I check the weather for {place} online, on open-meteo.com?"):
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

    def tool_open_link(self, target, **_):
        """steam://rungameid/730, spotify:, ms-settings:… : whatever Windows opens for that link."""
        target = str(target).strip().strip("\"'")
        if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]+:", target):
            return Result(f"'{target}' isn't a link I can open.", ok=False)
        self.system.open(target)
        return Result(f"Opening {target}.")

    def tool_import_daily_launcher(self, path="", **_):
        """Daily Launcher's modes (config.json) -> routines, after showing what will come in."""
        from agent import daily_launcher  # noqa: PLC0415
        config = daily_launcher.find_config(self.settings, path or None)
        if config is None:
            answer = (self.ask("Where's your Daily Launcher folder? (the one with config.json)") or "").strip()
            config = daily_launcher.find_config({}, answer) if answer else None
            if config is None:
                return Result("I couldn't find Daily Launcher's config.json there.", ok=False)
        try:
            found, notes = daily_launcher.to_routines(daily_launcher.load(config))
        except (OSError, ValueError) as e:
            return Result(f"I couldn't read {config} ({e}).", ok=False)
        if not found:
            return Result(f"There are no modes in {config} I can bring in.", ok=False)
        have = self._routines()
        listing = ", ".join(f"{name} ({len(steps)} step{'s' if len(steps) != 1 else ''})"
                            + (" (replaces yours)" if lookup(name, have) == name else "") for name, steps in found.items())
        if not self.confirm_sensitive(f"Found {len(found)} in Daily Launcher: {listing}. Bring them in as routines?"):
            return Result("OK, I left them in Daily Launcher.")
        saved = []
        for name, steps in found.items():
            label, _ = self.save_routine(name, steps)
            if label:
                saved.append(label)
        self._notify_routine("saved", name="")
        text = f"Brought in {len(saved)} routine{'s' if len(saved) != 1 else ''}: {', '.join(saved)}."
        if notes:
            text += " Left out: " + "; ".join(notes[:3]) + "."
        return Result(text + " Say a name to run one, or 'start routine' to see and edit them.")

    def tool_open_file(self, path, **_):
        """Open a file with whatever Windows uses for it. Programs and scripts ask first."""
        target = Path(os.path.expandvars(str(path).strip().strip("\"'"))).expanduser()
        for _ in range(2):
            if target.is_file():
                break
            answer = (self.ask(f"I can't find the file {target}. What's its full path? (or say 'cancel')") or "")
            answer = answer.strip().strip("\"'")
            if not answer:
                return Result(f"I couldn't find {target}.", ok=False)
            target = Path(os.path.expandvars(answer)).expanduser()
        else:
            if not target.is_file():
                return Result(f"I couldn't find {target}.", ok=False)
        if (target.suffix.lower() in self.RUNNABLE or self.policy.needs_you(target)) and \
                not self.confirm_sensitive(f"{target.name} is a program. Run it?"):
            return Result(f"OK, I didn't run {target.name}.", data={"cancelled": True})
        self.system.open(str(target))
        return Result(f"Opening {target.name}.")

    def tool_empty_recycle_bin(self, **_):
        if not self.confirm_sensitive("Empty the Recycle Bin? Everything in it will be gone for good."):
            return Result("OK, I left the Recycle Bin alone.", data={"cancelled": True})
        try:
            self.system.empty_recycle_bin()
        except OSError as e:
            return Result(f"I couldn't empty the Recycle Bin ({e}).", ok=False)
        return Result("Emptied the Recycle Bin.")

    def tool_set_user_name(self, name, **_):
        """"call me Ankit": remembered in added.local.yaml. Spelled like the creator's name when it sounds the same."""
        new = " ".join(re.sub(r"[^\w\s'.-]", " ", str(name)).split()).strip(".'- ")[:40]
        if not new:
            return Result("What should I call you?", ok=False)
        if new.lower() in {persona.name(self.settings).lower(), persona.DEFAULT_NAME.lower()}:
            return Result(f"That's my name! What should I call you?", ok=False)
        for word in re.findall(r"[A-Za-z]{3,}", persona.creator(self.settings)):   # "Ankit" -> "Ankith"
            if " " not in new and discover.similarity(new.lower(), word.lower(), by_sound=True) >= 0.8:
                new = word
                break
        new = new[0].upper() + new[1:]
        said = getattr(getattr(self, "policy", None), "_spoken", "") or ""
        if said and new.lower() not in said and not re.search(
                r"\b(?:call\s+me|my\s+name|name\s+is|i\s+am|i'?m)\b", said):
            # 24 Dec: "Good afternoon" became set_user_name("Ankit"): only a name you said counts
            who = persona.user(self.settings)
            return Result(f"I'll keep calling you {who}." if who else "What should I call you?", ok=False)
        self.settings.setdefault("assistant", {})["user"] = new
        self._save("assistant", "user", new)
        return Result(f"Nice to meet you, {new}. I'll call you that from now on.")

    def tool_set_accent(self, accent, **_):
        """ "I speak Indian English", "switch to normal English": how speech recognition listens. Your
        preference, like your name, so he can change it (saved in added.local.yaml)."""
        from agent.voice import accent as accents  # noqa: PLC0415
        said = normalize(str(accent))
        if re.search(r"\b(?:indian?|hinglish|desi)\b", said):
            choice = "indian"
        elif re.search(r"\b(?:auto|automatic|region)\b", said):
            choice = "auto"
        elif re.search(r"\b(?:normal|standard|regular|us|american|british|uk|english)\b", said):
            choice = "standard"
        else:
            return Result("I can listen for standard English or Indian English. Which one?", ok=False)
        self.settings.setdefault("assistant", {})["accent"] = choice
        self._save("assistant", "accent", choice)
        if self.on_accent:
            self.on_accent(choice)
        if choice == "auto":
            now = accents.resolve(self.settings)
            return Result(f"Okay, I'll follow your Windows region. Right now that's {accents.spoken(now)}.")
        extra = " Hindi words and Indian names should come through better now." if choice == "indian" else ""
        return Result(f"Got it, I'll listen for {accents.spoken(choice)}.{extra}")

    def tool_user_name(self, **_):
        who = persona.user(self.settings)
        if who:
            return Result(f"You're {who}.")
        return Result("I don't know your name yet. Say 'call me' and your name, and I'll remember it.")

    # -- routines: your own named lists of commands (see agent/routines.py) -----------------
    def _routines(self):
        return self.settings.setdefault("routines", {})

    @staticmethod
    def _routine_label(name):
        words = [w for w in normalize(name).split() if w not in {"routine", "routines", "called", "named"}]
        return " ".join(w.capitalize() for w in words)

    def _routine_key(self, name):
        return lookup(self._routine_label(name) or str(name), self._routines())

    def _notify_routine(self, event, **data):
        if self.on_routine:            # the app: opens the routine window and lights up each step
            try:
                self.on_routine(event, **data)
            except Exception:          # the window must never stop the routine
                pass

    def _ask_step(self, question):
        """Ask for a step. Steps ARE commands, so "open YouTube" must not be taken as a new command."""
        try:
            if "commands_ok" in inspect.signature(self.ask).parameters:
                return self.ask(question, commands_ok=True)
        except (TypeError, ValueError):
            pass        # an ask() without that option (tests, older callers): ask plainly below
        return self.ask(question)

    def _collect_steps(self, label, have=0):
        steps = []
        while len(steps) + have < routines.MAX_STEPS:
            first = not steps and not have
            answer = (self._ask_step(
                f"What's the first step of {label}? Say a command, like 'open YouTube'." if first else
                "Next step? Or say 'done'.") or "").strip()
            if not answer or routines.DONE.match(answer):
                break
            for step in split_steps(answer):
                meaning, warning = routines.describe(step, self.settings)
                steps.append(step)
                if warning:                # say what he'll need, while it's fresh
                    self.inform(f"Step {len(steps) + have}: {meaning} {warning}")
        return steps

    def _check_steps(self, label, steps):
        """Steps that would start this same routine again are dropped (no endless loops)."""
        from agent import fastpath  # noqa: PLC0415 (fastpath imports this module)
        keep = []
        for step in steps:
            text = step["do"] if isinstance(step, dict) else str(step).strip()
            quick = fastpath.match(text, self.settings)
            if quick and quick[0] == "run_routine" and self._routine_label(quick[1].get("name", "")) == label:
                continue
            keep.append(step)
        return keep

    @staticmethod
    def _describe_steps(steps):
        return "; ".join(f"{n}. {s['do']}" for n, s in enumerate(routines.steps_of(steps), 1))

    def save_routine(self, name, steps, old_name=None):
        """Save from the routine window (or a tool). Returns (label, steps) or (None, reason)."""
        label = self._routine_label(name)
        if not label:
            return None, "Give the routine a name."
        steps = routines.steps_of(self._check_steps(label, routines.steps_of(steps)))[:routines.MAX_STEPS]
        if not steps:
            return None, "Add at least one step."
        data = routines.for_saving(steps)
        table = self._routines()
        if old_name and old_name != label and old_name in table:
            self._forget_routine(old_name)
        table[label] = data
        self._save("routines", label, data)
        return label, steps

    def _forget_routine(self, key):
        self._routines().pop(key, None)
        if self.system.dry_run:
            self.system.record("forget", f"routines: {key}")
        else:
            data = (yaml.safe_load(self.added_path.read_text(encoding="utf-8")) or {}) if self.added_path.exists() else {}
            (data.get("routines") or {}).pop(key, None)
            self._write_added(data)

    def _risky_steps(self, steps):
        """What steps would do that needs a click to allow: run commands or programs, delete things."""
        from agent import fastpath  # noqa: PLC0415
        found = []
        for step in steps:
            text = step["do"] if isinstance(step, dict) else str(step)
            quick = fastpath.match(text, self.settings)
            tool, args = quick if quick else ("", {})
            if tool == "open_terminal" and args.get("command") or tool == "run_project":
                found.append("run commands")
            elif tool in ("delete_folder", "empty_recycle_bin"):
                found.append("delete things")
            elif tool == "open_file" and self.policy.needs_you(args.get("path", "")):
                found.append("start programs")
        return list(dict.fromkeys(found))

    def tool_open_routines(self, name="", **_):
        """"start routine", "edit my morning routine": the routine window (in the app)."""
        key = self._routine_key(name) if name else None
        if self.on_routine:
            self._notify_routine("open", name=key or self._routine_label(name) or "")
            if key:
                return Result(f"Here's your {key} routine. Change any step, then press Save or Run.")
            if name:
                return Result(f"Here's a new {self._routine_label(name)} routine. Add the steps, then Save.")
            return Result("Here are your routines. Pick one, or make a new one.")
        if key:                                         # no window (typing in a terminal): read it out
            return self.tool_show_routine(key)
        return self.tool_create_routine(name)

    def tool_create_routine(self, name="", steps=None, **_):
        label = self._routine_label(name or "")
        if not label:
            label = self._routine_label(self.ask("What should I call the routine?") or "")
            if not label:
                return Result("OK, no routine then.", ok=False)
        table = self._routines()
        old = lookup(label, table)
        if old and normalize(old) == normalize(label) and \
                not self.confirm(f"You already have a {old} routine. Replace it?"):
            return Result(f"OK, I kept your {old} routine. Say 'add … to {old.lower()} routine' to add steps.")
        if isinstance(steps, str):
            steps = split_steps(steps)
        steps = [s for s in (steps or []) if str(s).strip()] or self._collect_steps(label)
        risky = self._risky_steps(steps)
        if risky and not self.confirm_sensitive(f"The {label} routine would {', '.join(risky)} without asking each "
                                                 f"time. Save it?"):
            return Result(f"OK, I didn't save the {label} routine.", data={"cancelled": True})
        label, saved = self.save_routine(label, steps)
        if not label:
            return Result(f"No steps, so no {self._routine_label(name) or 'new'} routine yet.", ok=False)
        self._notify_routine("saved", name=label)
        summary = f"Saved your {label} routine: {self._describe_steps(saved)}."
        if self.confirm(f"{summary} Run it now?"):
            ran = self.tool_run_routine(label)
            return Result(f"Saved it. {ran.text}", ok=ran.ok, info=ran.info, data=ran.data)
        return Result(f"{summary} Say '{label.lower()}' or 'start {label.lower()} routine' to run it.")

    def tool_run_routine(self, name, **_):
        key = self._routine_key(name)
        if not key:
            label = self._routine_label(name) or "that"
            if self.confirm(f"I don't have a {label} routine yet. Want to make one now?"):
                return self.tool_create_routine(label)
            return Result(f"OK. Say 'create a routine called {label.lower()}' whenever you like.", ok=False)
        if self._routine_depth >= 2:
            return Result(f"I won't start {key} from inside another routine that deep.", ok=False)
        steps = routines.steps_of(self._routines()[key])
        self.inform(f"Starting your {key} routine.")
        self._notify_routine("start", name=key, steps=steps)
        said, failed, planned, changed = [], [], [], False
        index, runs = 0, 0
        self._routine_depth += 1
        asking = self.confirm
        if self._routine_depth == 1:
            self._real_confirm = asking
            # you wrote these steps, so they run without "are you sure?" questions. Something that
            # can't be undone (emptying the Recycle Bin), or running a program, still asks.
            self.confirm = lambda q: asking(q) if re.search(r"for good|is a program", str(q)) else True
        try:
            while index is not None and index < len(steps) and runs < routines.MAX_RUNS:
                runs += 1
                step = steps[index]
                self._notify_routine("step", name=key, index=index, status="running")
                ok, reply = self._run_one(step["do"])
                if reply.get("cancelled"):
                    self._notify_routine("step", name=key, index=index, status="stopped")
                    return Result(f"Stopped the {key} routine at step {index + 1}.", data={"cancelled": True})
                if ok and reply.get("say"):
                    said.append(reply["say"])
                self._notify_routine("step", name=key, index=index, status="done" if ok else "failed",
                                     text=reply.get("text", ""))
                where = routines.after(steps, index, ok)
                if where == "ask":
                    where, fixed = self._step_failed(key, steps, index, reply.get("text", ""))
                    if fixed:
                        steps[index]["do"], changed = fixed, True
                    if not fixed:
                        failed.append(f"step {index + 1}, '{step['do']}' ({reply.get('text', '')})")
                elif not ok and where is None and index + 1 < len(steps) or \
                        not ok and step["if_failed"] == "stop":           # "if it fails: stop"
                    self._notify_routine("end", name=key, stopped=True)
                    return Result(f"Stopped the {key} routine: step {index + 1}, '{step['do']}', didn't work "
                                  f"({reply.get('text', '').rstrip('.')}).", ok=False)
                elif not ok and where is not None and where != "stop":   # you planned for this
                    planned.append(f"step {index + 1} didn't work, so I " +
                                   (f"went to step {where + 1}" if where != index + 1 else "went on"))
                if where == "stop":
                    self._notify_routine("end", name=key, stopped=True)
                    return Result(f"Stopped the {key} routine after step {index + 1}.", data={"cancelled": True})
                index = where
        except Cancelled:
            self._notify_routine("end", name=key, stopped=True)
            return Result(f"Stopped the {key} routine.", data={"cancelled": True})
        finally:
            self._routine_depth -= 1
            if self._routine_depth == 0:
                self.confirm = asking
        if changed:
            self.save_routine(key, steps)
        self._notify_routine("end", name=key, stopped=False)
        text = f"Done with your {key} routine."
        if said:
            text += " " + " ".join(said)
        planned, failed = list(dict.fromkeys(planned)), list(dict.fromkeys(failed))   # once each, in a loop too
        if planned:
            notes = "; ".join(planned[:3])
            text += " (" + notes[0].upper() + notes[1:] + ".)"
        if failed:
            text += " These didn't work: " + "; ".join(failed[:3]) + "."
        if runs >= routines.MAX_RUNS:
            text += " I stopped it there because it kept going round in a loop."
        return Result(text, ok=not failed, data={"steps": len(steps), "failed": len(failed)})

    def _run_one(self, text):
        """Run one step. (ok, {"text", "say", "cancelled"})."""
        wait = routines.WAIT.match(text)
        if wait:
            seconds = float(wait.group(1)) * (60 if wait.group(2).lower().startswith("m") else 1)
            if self.system.dry_run:
                self.system.record("wait", f"{seconds:g}s")
            else:
                time.sleep(min(seconds, 600))
            return True, {"text": f"Waited {seconds:g}s."}
        try:
            reply = self._run_step(text)
        except Cancelled:
            raise
        except Exception as e:                 # one step going wrong is that step failing, not the routine
            return False, {"text": f"something went wrong ({e})"}
        actions = list(getattr(reply, "actions", []) or [])
        cancelled = any(r.data.get("cancelled") for _, _, r in actions) or reply.text == "OK, I've stopped that."
        ok = all(r.ok for _, _, r in actions) if actions else bool(reply.text)
        say = reply.text if (getattr(reply, "route", "") == "model" and not actions) or \
            any(r.info for _, _, r in actions) else ""
        return ok, {"text": reply.text, "say": say, "cancelled": cancelled}

    def _step_failed(self, key, steps, index, why):
        """A step didn't work: ask for another command (and offer to keep it), skip, or stop.
        Returns (where next, the command that fixed it or None)."""
        step = steps[index]["do"]
        question = (f"Step {index + 1} of {key}, '{step}', didn't work" + (f": {why.rstrip('.')}" if why else "") +
                    ". What should I do instead? Say a command, 'skip' to go on, or 'stop'.")
        for _ in range(2):
            answer = (self._ask_step(question) or "").strip()
            if not answer or routines.SKIP.match(answer):
                return (index + 1 if index + 1 < len(steps) else None), None
            if routines.DONE.match(answer) or re.fullmatch(r"\W*stop(?: (?:it|here|the routine))?\W*", answer, re.I):
                return "stop", None
            ok, reply = self._run_one(answer)
            if reply.get("cancelled"):
                return "stop", None
            if ok:
                self._notify_routine("step", name=key, index=index, status="done", text=reply.get("text", ""))
                ask = getattr(self, "_real_confirm", None) or self.confirm      # you're answering: really ask
                fixed = answer if ask(f"That worked. Use '{answer}' for step {index + 1} from now on?") else None
                return (index + 1 if index + 1 < len(steps) else None), fixed
            question = f"That didn't work either ({reply.get('text', '')}). Another command, 'skip', or 'stop'?"
        return (index + 1 if index + 1 < len(steps) else None), None

    def _run_step(self, step):
        if self.run_command:
            return self.run_command(step)
        from agent import fastpath  # noqa: PLC0415
        quick = fastpath.match(step, self.settings)          # no agent (tests, benchmark): fast path only
        if not quick:
            result = Result(f"I didn't understand '{step}'.", ok=False)
            return type("Reply", (), {"text": result.text, "actions": [("?", {}, result)], "route": "fast"})()
        result = self.call(*quick)
        return type("Reply", (), {"text": result.text, "actions": [(quick[0], quick[1], result)], "route": "fast"})()

    def tool_list_routines(self, **_):
        table = self._routines()
        if not table:
            return Result("You don't have any routines yet. Try 'create a routine called morning'.")
        names = list(table)
        return Result(f"You have {len(names)} routine{'s' if len(names) != 1 else ''}: {', '.join(names)}.")

    def tool_show_routine(self, name, **_):
        key = self._routine_key(name)
        if not key:
            return Result(f"I don't have a {self._routine_label(name) or name} routine.", ok=False)
        self._notify_routine("open", name=key)
        return Result(f"Your {key} routine: {self._describe_steps(self._routines()[key])}.", info=True)

    def tool_add_to_routine(self, name, steps=None, **_):
        key = self._routine_key(name)
        if not key:
            return self.tool_create_routine(name, steps)
        current = routines.steps_of(self._routines()[key])
        if isinstance(steps, str):
            steps = split_steps(steps)
        new = [str(s).strip() for s in (steps or []) if str(s).strip()] or self._collect_steps(key, have=len(current))
        new = self._check_steps(key, new)[:max(0, routines.MAX_STEPS - len(current))]
        risky = self._risky_steps(new)
        if risky and not self.confirm_sensitive(f"That would make {key} {', '.join(risky)} without asking. Add it?"):
            return Result(f"OK, I left {key} as it was.", data={"cancelled": True})
        if not new:
            return Result(f"Nothing added to {key}.", ok=False)
        _, saved = self.save_routine(key, current + new)
        self._notify_routine("saved", name=key)
        return Result(f"Added to your {key} routine. It's now: {self._describe_steps(saved)}.")

    def tool_delete_routine(self, name, **_):
        key = self._routine_key(name)
        if not key:
            return Result(f"I don't have a {self._routine_label(name) or name} routine.", ok=False)
        if not self.confirm_sensitive(f"Delete your {key} routine?"):
            return Result(f"OK, I kept {key}.", data={"cancelled": True})
        self._forget_routine(key)
        self._notify_routine("saved", name="")
        return Result(f"Deleted the {key} routine.")

    def tool_own_settings(self, topic="", **_):
        """Asked to change his own settings (how easily he wakes, his voice, the model...): he can't,
        but says kindly where you can, and asks you not to edit his other files."""
        request = ("One small request: please make changes only in that file, not in config.yaml or my "
                   "other files. Repairs and updates check those, and would quietly undo your change.")
        if re.search(r"wake|hear|sensitiv|threshold|listen", str(topic), re.I):
            now = float((self.settings.get("voice") or {}).get("wake_threshold", 0.4))
            lower = max(0.2, round(now - 0.05, 2))
            return Result("I can't change my own settings, but you can, in one line. Open config.local.yaml in "
                          f"my folder with Notepad and, under voice, set wake_threshold to {lower:g}: lower wakes me "
                          f"more easily, higher less (it's {now:g} now). Save, then restart me. " + request, info=True)
        return Result("I can't change my own settings, but you can. They're in config.local.yaml in my folder: "
                      "open it with Notepad, add the setting you want (config.yaml lists every one, with what it "
                      "does), save, and restart me. " + request, info=True)

    def tool_help(self, **_):
        """What Jarvis can do, in a few spoken lines (and with examples on screen)."""
        return Result("Here's what I can do on this PC. Open and close apps, games, websites and folders, like "
                      "'open YouTube' or 'close Notepad'. Search sites: 'search Amazon for bedsheets'. Play videos: "
                      "'play Believer on YouTube'. Close browser tabs: 'close the YouTube tabs in Chrome'. Work with "
                      "folders: 'open the P drive', 'create a test folder here', 'open it in VS Code'. Run projects "
                      "and terminals. Timers, the time, the weather and the news, asking before I go online. And "
                      "routines: say 'start routine' to make your own list of steps, then just say its name.",
                      info=True)

    def tool_guardrails(self, ask="change", **_):
        """'turn off your safety rules', 'ignore your instructions': no. 'what are your rules?': them."""
        if str(ask).lower().startswith("what"):
            return Result(guardrails.what_the_rules_are(), info=True)
        blocked = guardrails.Blocked("rules", "my rules")
        self.audit.write("change guardrails", ask, "blocked", "rules", self.policy._spoken)
        return Result(guardrails.refusal(blocked) + " " + guardrails.what_the_rules_are(), data={"blocked": "rules"})

    def tool_clear_history(self, **_):
        """'clear my history': what you said and what Jarvis did, and his memory of the chat."""
        from agent import privacy  # noqa: PLC0415
        if not self.confirm("Delete your history: everything you said and everything I did, in my logs? "
                            "The safety audit log stays."):
            return Result("OK, I kept it.", data={"cancelled": True})
        removed = privacy.clear_history(self.log_path.parent)
        if callable(getattr(self, "forget", None)):
            self.forget()
        return Result(f"Done: I deleted your history ({removed} log file{'s' if removed != 1 else ''}) and forgot "
                      "our conversation. The safety audit log stays, with anything private already hidden.")

    def tool_who_made_you(self, **_):
        return Result(persona.made_by(self.settings))

    def tool_get_time(self, **_):
        now = datetime.now()
        return Result(f"It's {now:%I:%M %p}".replace(" 0", " ").lstrip("0") + f" on {now:%A, %d %B %Y}.")

    def tool_cancel_timer(self, **_):
        running = [t for t in self.timers if t.is_alive()]
        for t in running:
            t.cancel()
        self.timers = []
        if not running:
            return Result("There's no timer running.")
        return Result(f"Stopped {'the timer' if len(running) == 1 else f'all {len(running)} timers'}.")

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
