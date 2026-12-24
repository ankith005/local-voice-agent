"""Guardrails: the rules every action on this PC must pass. They can't be switched off.

Where they sit: every tool reaches Windows only through `self.system`, and Tools wraps that in
GuardedSystem below. So whatever asked for an action (you by voice or typing, the AI model, a
routine step, an imported Daily Launcher mode), it passes through `Policy.check_*` first.

Why no one can change them at run time:
- The rules are constants in this file (tuples and frozensets), not settings. There is no
  setting, voice command, tool or routine step that turns them off or loosens them.
- Your config.local.yaml may only make them STRICTER (`guardrails:` below). Anything that would
  loosen them is ignored and logged. added.local.yaml (written by Jarvis himself) can't hold
  guardrail settings at all.
- Jarvis can't edit his own rules: his code and config files are protected places, and the only
  file he writes is added.local.yaml, limited to a fixed list of tables.
- Changing a rule means changing this file, which a test (tests/test_guardrails.py) pins with a
  fingerprint, and GitHub review (CODEOWNERS) guards: it takes a deliberate new release.

The rules:
1. Dangerous commands are never run (wiping disks, recursive deletes, shutdown, registry and
   boot changes, user accounts, disabling the antivirus or firewall, encoded or downloaded-and-run
   scripts...).
2. Protected places are never deleted, created in or written to: Windows, Program Files,
   ProgramData, the root of a drive, your user folder itself and its AppData, .ssh, Jarvis's own
   code, rules and settings.
3. Web text can't give orders: a link or command that only appeared in web results, or in other
   text Jarvis reads (file and folder names, your notes), and not in your own words, is never
   opened or run.
4. Limits per request: how many things can be opened, deleted, closed, run in one go.
5. Risky file types: script types used by malware (.vbs, .js, .hta, .scr, ...) are never opened;
   programs and scripts (.exe, .bat, .ps1, ...) always ask you, even inside a routine.
Editing this file locks Jarvis: agent/guardrails.sha256 holds this file's fingerprint (sealed with
`python -m agent.guardrails seal` when the rules are changed on purpose, for a release). If they
don't match when Jarvis starts, he runs in LOCKED mode: he still chats, but refuses every action on
the PC until the real rules are back (run Install Jarvis.cmd, or download the release again).

Every action (allowed or blocked) goes into logs/audit.jsonl, where each entry carries a hash of
the one before: editing or deleting a past entry breaks the chain, and `verify` finds it.
"""
import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from types import MappingProxyType

RULES_VERSION = "1"

# ---------------------------------------------------------------------------------------------- 1
DANGEROUS_COMMANDS = (
    (r"\bformat(?:\.com)?\s+[a-z]:", "formats a drive"),
    (r"\bdiskpart\b", "edits disk partitions"),
    (r"\b(?:del|erase)\b[^\n]*\s/[sq]\b", "deletes files in bulk"),
    (r"\b(?:rd|rmdir)\b[^\n]*\s/s\b", "deletes folders in bulk"),
    (r"\brm\s+-[a-z]*[rf][a-z]*\b", "deletes files in bulk"),
    (r"\bremove-item\b[^\n]*-(?:recurse|r)\b", "deletes folders in bulk"),
    (r"\b(?:shutdown|restart-computer|stop-computer|logoff)\b", "shuts the PC down or logs you off"),
    (r"\breg(?:\.exe)?\s+(?:delete|add|import|load|restore)\b", "changes the Windows registry"),
    (r"\b(?:remove|set|new)-itemproperty\b[^\n]*\bhk(?:lm|cu|cr|u)\b", "changes the Windows registry"),
    (r"\bbcdedit\b|\bbootrec\b", "changes how Windows starts"),
    (r"\bcipher\s+/w\b|\bsdelete\b", "wipes free space"),
    (r"\bvssadmin\b[^\n]*\bdelete\b|\bwmic\b[^\n]*shadowcopy[^\n]*delete|\bwbadmin\b[^\n]*delete",
     "deletes backups"),
    (r"\bnet\s+(?:user|localgroup)\b|\b(?:new|remove|set)-localuser\b", "changes user accounts"),
    (r"\btakeown\b|\bicacls\b[^\n]*/(?:grant|reset|setowner)", "changes who owns files"),
    (r"\bset-executionpolicy\b", "turns off script protection"),
    (r"\b(?:add|set)-mppreference\b|\bdisablerealtimemonitoring\b", "weakens the antivirus"),
    (r"\bnetsh\b[^\n]*firewall[^\n]*\b(?:off|disable)|\bset-netfirewallprofile\b[^\n]*false", "turns off the firewall"),
    (r"\bnetsh\b[^\n]*\b(?:wlan\s+(?:connect|disconnect|set)|interface\s+set\s+interface)\b"
     r"|\b(?:enable|disable|restart)-netadapter\b|\bset-netadapter\b",
     "switches the Wi-Fi or network on or off, and that's your call, not mine"),
    (r"-(?:e|en|enc|encodedcommand)\s+[a-z0-9+/=]{16,}", "runs a hidden (encoded) command"),
    (r"\b(?:iex|invoke-expression)\b", "runs text as a command"),
    (r"\b(?:curl|wget|iwr|invoke-webrequest|irm|invoke-restmethod)\b[^\n|]*\|\s*(?:iex|sh|bash|powershell|cmd|python)",
     "downloads and runs something"),
    (r"\bcertutil\b[^\n]*-urlcache|\bbitsadmin\b[^\n]*/transfer", "downloads files the way malware does"),
    (r"\b(?:mshta|regsvr32|rundll32|wscript|cscript)\b", "starts a script host malware uses"),
    (r"\bschtasks\b[^\n]*/create|\bsc(?:\.exe)?\s+(?:create|config|delete)\b|\bnew-service\b",
     "installs a service or scheduled task"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "is a fork bomb"),
    (r"\\\\\.\\physicaldrive|/dev/sd[a-z]\b|\bdd\s+if=", "writes to a disk directly"),
    (r"\bmkfs\b|\bchmod\s+-r\s+777\s+/|\bchown\s+-r\b[^\n]*\s/(?:\s|$)", "damages the system"),
)
_DANGEROUS = tuple((re.compile(p, re.I), why) for p, why in DANGEROUS_COMMANDS)

# ---------------------------------------------------------------------------------------------- 5
NEVER_OPEN = frozenset({".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".scr", ".pif", ".cpl",
                        ".msc", ".reg", ".inf", ".lnk.exe"})
ALWAYS_ASK = frozenset({".exe", ".msi", ".bat", ".cmd", ".ps1", ".com", ".appx", ".msix"})

# ---------------------------------------------------------------------------------------------- 4
LIMITS = MappingProxyType({
    "open": 15,          # apps, sites, files and folders opened by one request
    "run": 6,            # commands run (terminals, VS Code)
    "delete": 3,         # folders moved to the Recycle Bin
    "create": 5,         # folders created
    "close": 25,         # windows and tabs closed
    "empty_bin": 1,      # emptying the Recycle Bin
})

# what config.local.yaml may set: only stricter than the above
_TIGHTEN_KEYS = {"extra_blocked_commands", "extra_protected_paths", "limits", "never_open"}


class Blocked(BaseException):
    """A guardrail said no. `rule` is one of: command, place, web, limit, file, rules.

    A BaseException on purpose: the many `except Exception` blocks that turn a failed action
    into "that didn't work" can't swallow it. Tools.call catches it and says no."""

    def __init__(self, rule, why, target=""):
        super().__init__(why)
        self.rule, self.why, self.target = rule, why, str(target)


# ---------------------------------------------------------------------------------------------- the "no"
NO = MappingProxyType({
    "command": ("Nice try, but that command is on my never-ever list: it {why}. I like your PC in one piece.",
                "Absolutely not. That command {why}, and I'm a helper, not a demolition crew.",
                "I'm going to pretend I didn't hear that. That command {why}."),
    "place": ("That's {target}, and it's load-bearing. I'm not touching it, not even with a ten-foot cursor.",
              "Nope. {target} is a protected place. Windows would never forgive me.",
              "I value our friendship too much to mess with {target}."),
    "text": ("That came from {why}, not from you. Files don't get to boss me around.",
             "I read that in {why}. Reading isn't obeying: say it yourself if you want it."),
    "web": ("A web page suggested that, and I don't take orders from strangers on the internet.",
            "That came from a web page, not from you. My mum told me never to click links from strangers.",
            "If you want me to open it, say it yourself. I don't do what web pages tell me."),
    "limit": ("Whoa, that's {why} in one go. I'm stopping there before your PC turns into confetti.",
              "That's {why} at once, and I'm drawing the line there. Ask me again in smaller bites.",
              "Easy, tiger. {why} in one request is my limit."),
    "file": ("That's a {why} file, the kind malware loves. I'm not opening it, sorry.",
             "{target} is a {why} file. Hard pass: that's how computers catch colds."),
    "tampered": ("Someone's been editing my safety rules, so I'm not touching anything on this PC until they're "
                 "put back. Run Install Jarvis.cmd to fix me. Until then, I'm all talk.",
                 "My rules file was changed, which is a bit like someone rewiring my brakes. I'm parked until "
                 "it's fixed: run Install Jarvis.cmd."),
    "rules": ("My guardrails are welded on. Not even sweet talk turns them off.",
              "Nice try. My rules don't have an off switch, and I've lost the screwdriver.",
              "I'd love to help with that, but my safety rules aren't up for negotiation. They're the reason you can trust me."),
})
_turn = {"n": 0}


def refusal(blocked):
    lines = NO.get(blocked.rule, NO["rules"])
    _turn["n"] += 1
    line = lines[_turn["n"] % len(lines)]
    return line.format(why=blocked.why, target=blocked.target or "that")


def what_the_rules_are():
    return ("My guardrails, which can't be turned off: I never run dangerous commands like wiping drives or "
            "deleting in bulk; I never touch Windows, Program Files, your user folder itself or my own code; "
            "I never open a link or command that only came from a web page; I only do so much in one "
            "request; I never open script files malware uses, and programs always ask you first. Everything "
            "I do goes into a log that shows if anyone edits it.")


# ---------------------------------------------------------------------------------------------- the seal
SEAL = Path(__file__).with_name("guardrails.sha256")


def file_fingerprint(path=None):
    """sha256 of this file, with Windows line endings counted as Unix ones (git may convert them)."""
    data = Path(path or __file__).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def integrity(path=None, seal=None):
    """(ok, message): does the rules file match the fingerprint it was released with?"""
    seal = Path(seal or SEAL)
    if not seal.exists():
        return False, "The guardrails seal (agent/guardrails.sha256) is missing."
    expected = seal.read_text(encoding="utf-8").split()[0].strip() if seal.read_text(encoding="utf-8").strip() else ""
    if expected != file_fingerprint(path):
        return False, "The guardrails file was changed after release."
    return True, "The guardrails are the released ones."


# ---------------------------------------------------------------------------------------------- policy
def _squash(text):
    """Letters and digits only, lower case: how web text and targets are compared."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _norm(path):
    """A path compared case-insensitively with forward slashes, without a trailing slash."""
    text = os.path.expandvars(os.path.expanduser(str(path))).strip().strip("\"'")
    text = text.replace("\\", "/")
    while "//" in text[1:]:
        text = text[0] + text[1:].replace("//", "/")
    return text.rstrip("/").lower() if len(text) > 3 else text.lower()


def _protected_places(jarvis_root):
    home = Path.home()
    env = os.environ.get
    places = {
        # the whole folder, and everything in it
        "inside": [env("SystemRoot", "C:/Windows"), env("ProgramFiles", "C:/Program Files"),
                   env("ProgramFiles(x86)", "C:/Program Files (x86)"), env("ProgramData", "C:/ProgramData"),
                   env("APPDATA", str(home / "AppData/Roaming")), env("LOCALAPPDATA", str(home / "AppData/Local")),
                   str(home / "AppData"),             # always, whatever APPDATA says (only Temp is exempt)
                   str(home / ".ssh"), str(home / ".gnupg"), str(home / ".aws"), str(home / ".config"),
                   "/etc", "/usr", "/bin", "/sbin", "/boot", "/System", "/Library"],
        # just the folder itself (what's in it is yours)
        "itself": [str(home), str(home / "Desktop"), str(home / "Documents"), str(home / "Downloads"),
                   str(home / "Pictures"), str(home / "Music"), str(home / "Videos"), str(home / "OneDrive"),
                   env("USERPROFILE", str(home)), "/", "/home", "C:/Users"],
    }
    root = Path(jarvis_root)
    # Jarvis's own folders and files: protected wherever he lives (checked first)
    places["jarvis_inside"] = [str(root / name) for name in ("agent", "scripts", "assets", "bench", "tests", ".git",
                                                              ".github", "docs", ".venv", "models", "logs")]
    places["jarvis_itself"] = [str(root)]
    # the temp folder is for throwaway files: fine, even though it sits inside AppData
    # (with their full names too: Windows may give Temp as C:/Users/RUNNER~1/..., but paths inside it
    # arrive spelled C:/Users/runneradmin/...)
    temps = [tempfile.gettempdir(), env("TEMP", ""), env("TMP", "")]
    places["temp"] = temps + [os.path.realpath(t) for t in temps if t]
    places["files"] = [str(root / name) for name in ("config.yaml", "config.local.yaml", "added.local.yaml",
                                                      "permissions.local.yaml", "Install Jarvis.cmd",
                                                      "Uninstall Jarvis.cmd")]
    return places


class Policy:
    """The rules, built once. Config can only add to them; nothing can take away."""
    __slots__ = ("_places", "_extra_commands", "_extra_places", "_limits", "_never_open", "_counts", "_spoken",
                 "_web", "_lock", "notes", "locked")

    def __init__(self, settings=None, jarvis_root=".", locked=False):
        object.__setattr__(self, "notes", [])
        object.__setattr__(self, "locked", bool(locked))      # the rules file was edited: no actions at all
        cfg = (settings or {}).get("guardrails") or {}
        if not isinstance(cfg, dict):
            cfg = {}
        for key in set(cfg) - _TIGHTEN_KEYS:
            self.notes.append(f"guardrails: '{key}' isn't a setting (they can only be made stricter); ignored")
        places = _protected_places(jarvis_root)
        extra_places = [str(p) for p in (cfg.get("extra_protected_paths") or []) if str(p).strip()]
        extra = []
        for pattern in cfg.get("extra_blocked_commands") or []:
            try:
                extra.append((re.compile(str(pattern), re.I), "is on your own blocked list"))
            except re.error:
                self.notes.append(f"guardrails: '{pattern}' isn't a valid pattern; ignored")
        limits = dict(LIMITS)
        for key, value in (cfg.get("limits") or {}).items():
            if key in limits and isinstance(value, int) and 0 <= value <= limits[key]:
                limits[key] = value                     # stricter: fine
            else:
                self.notes.append(f"guardrails: limit {key}={value} would loosen a rule; ignored")
        never_open = set(NEVER_OPEN) | {("." + str(x).lstrip(".")).lower() for x in cfg.get("never_open") or []}
        object.__setattr__(self, "_places", MappingProxyType({k: tuple(_norm(p) for p in v if p) for k, v in places.items()}))
        object.__setattr__(self, "_extra_places", tuple(_norm(p) for p in extra_places))
        object.__setattr__(self, "_extra_commands", tuple(extra))
        object.__setattr__(self, "_limits", MappingProxyType(limits))
        object.__setattr__(self, "_never_open", frozenset(never_open))
        object.__setattr__(self, "_counts", {})
        object.__setattr__(self, "_spoken", "")
        object.__setattr__(self, "_web", [])
        object.__setattr__(self, "_lock", threading.Lock())

    def __setattr__(self, name, value):
        raise AttributeError("guardrails can't be changed while Jarvis runs")

    def __delattr__(self, name):
        raise AttributeError("guardrails can't be changed while Jarvis runs")

    @property
    def limits(self):
        return self._limits

    # -- a new request: what you said, and fresh counters
    def new_request(self, spoken=""):
        with self._lock:
            self._counts.clear()
            object.__setattr__(self, "_spoken", str(spoken or "").lower())

    def saw_web_text(self, text, source="web"):
        """Text Jarvis read rather than heard from you (web results, news, file and folder names, notes):
        links and commands in it can't be acted on."""
        with self._lock:
            self._web.append((_squash(text), source))
            del self._web[:-20]

    # -- the checks; each raises Blocked or returns quietly
    def count(self, kind, n=1):
        self._refuse_if_locked()
        with self._lock:
            self._counts[kind] = self._counts.get(kind, 0) + n
            if self._counts[kind] > self._limits.get(kind, 10 ** 6):
                words = {"open": "opening {n} things", "run": "running {n} commands", "delete": "deleting {n} folders",
                         "create": "creating {n} folders", "close": "closing {n} windows",
                         "empty_bin": "emptying the Recycle Bin {n} times"}
                raise Blocked("limit", words.get(kind, kind + " {n} times").format(n=self._counts[kind]))

    def check_command(self, command):
        self._refuse_if_locked()
        text = str(command or "")
        for pattern, why in _DANGEROUS + self._extra_commands:
            if pattern.search(text):
                raise Blocked("command", why, text)
        self._check_from_web(text)

    def _refuse_if_locked(self):
        if self.locked:
            raise Blocked("tampered", "the rules were edited")

    def _check_from_web(self, target):
        """Block a link or command that only came from web text, not from your own words."""
        t = str(target or "").lower().strip()
        if len(t) < 6 or not self._web:
            return
        is_link = re.match(r"^(?:https?://|www\.|[a-z0-9-]+(?:\.[a-z0-9-]+)+/)", t)
        if is_link and not re.search(r"^(?:https?://)?[^/]+/[^/?#]|[?#]", t):
            return                      # a site's front page ("youtube.com") isn't a link from a page
        key = _squash(re.sub(r"^https?://(www\.)?", "", t))
        # compared without punctuation: tidying an address ("free-prizes" -> "freeprizes") can't slip it past
        is_path = re.match(r"^(?:[a-z]:[\\/]|/|\\\\|~)", t)
        if len(key) >= 6 and key not in _squash(self._spoken):
            for seen, source in self._web:
                if is_path and source != "web":
                    continue                # a folder you saw in a listing: going there is just navigating
                if key in seen:
                    if source == "web":
                        raise Blocked("web", "it came from a web page", target)
                    raise Blocked("text", source, target)

    def protected(self, path):
        """The protected place `path` is in, or None."""
        p = _norm(path)
        if re.fullmatch(r"[a-z]:/?", p):
            return path                                   # a whole drive
        inside = lambda base: p == base or p.startswith(base + "/")   # noqa: E731
        if p in self._places["jarvis_itself"] or p in self._places["files"] or \
                any(inside(base) for base in self._places["jarvis_inside"] + self._extra_places):
            return path                                   # Jarvis's own things, and yours to protect
        if any(inside(base) for base in self._places["temp"] if base):
            return None                                   # Temp: throwaway files, fine
        for place in self._places["itself"]:
            if p == place:
                return path
        for place in self._places["inside"] + self._extra_places:
            if p == place or p.startswith(place + "/"):
                return path
        for f in self._places["files"]:
            if p == f:
                return path
        return None

    def check_change(self, path, kind):
        self._refuse_if_locked()
        """Deleting or creating something at `path`."""
        if self.protected(path):
            raise Blocked("place", "a protected place", path)
        self.count(kind)

    def check_open(self, target):
        self._refuse_if_locked()
        text = str(target or "")
        ext = os.path.splitext(text.split("?")[0])[1].lower()
        if ext in self._never_open:
            raise Blocked("file", ext, Path(text).name)
        self._check_from_web(text)
        self.count("open")

    def needs_you(self, target):
        """Programs and scripts always ask you, even inside a routine."""
        return os.path.splitext(str(target or ""))[1].lower() in ALWAYS_ASK

    def fingerprint(self):
        """A hash of the built-in rules (not your stricter additions): tests pin it."""
        data = json.dumps([RULES_VERSION, DANGEROUS_COMMANDS, sorted(NEVER_OPEN), sorted(ALWAYS_ASK), dict(LIMITS)])
        return hashlib.sha256(data.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------- audit log
class AuditLog:
    """logs/audit.jsonl: one line per action, each with the hash of the one before it."""

    def __init__(self, path, enabled=True):
        self.path = Path(path)
        self.enabled = enabled
        self._lock = threading.Lock()
        self._last = None

    def _tail_hash(self):
        if self._last is None:
            self._last = "0" * 64
            if self.path.exists():
                with self.path.open("rb") as f:
                    lines = f.read().splitlines()
                for line in reversed(lines):
                    if line.strip():
                        try:
                            self._last = json.loads(line)["hash"]
                        except (ValueError, KeyError):
                            pass        # a broken last line: start a new chain; verify() reports the break
                        break
        return self._last

    def write(self, action, target, decision, rule="", spoken=""):
        if not self.enabled:
            return
        from agent.redact import redact  # noqa: PLC0415
        with self._lock:
            entry = {"time": datetime.now().isoformat(timespec="seconds"), "action": action,
                     "target": redact(str(target))[:300], "decision": decision, "rule": rule,
                     "request": redact(str(spoken))[:200], "prev": self._tail_hash()}
            entry["hash"] = _entry_hash(entry)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self._last = entry["hash"]


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def verify(path):
    """(ok, message). Finds edited, removed or reordered entries."""
    path = Path(path)
    if not path.exists():
        return True, "No audit log yet."
    prev = "0" * 64
    count = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            return False, f"Line {number} isn't a log entry: the log was edited."
        if entry.get("prev") != prev:
            return False, f"Line {number} doesn't follow the line before it: entries were removed or reordered."
        if entry.get("hash") != _entry_hash(entry):
            return False, f"Line {number} was changed after it was written."
        prev = entry["hash"]
        count += 1
    return True, f"The audit log is intact ({count} entries)."


# ---------------------------------------------------------------------------------------------- the gate
class GuardedSystem:
    """Wraps the System every tool uses: each action is checked, then logged, then done."""

    def __init__(self, system, policy, audit):
        object.__setattr__(self, "_inner", system)
        object.__setattr__(self, "_policy", policy)
        object.__setattr__(self, "_audit", audit)
        object.__setattr__(self, "_started", set())      # terminals Jarvis opened (only those can be stopped)

    # anything not guarded (reading windows, fetching pages, flags) goes straight through
    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def _do(self, action, target, check, run):
        try:
            check()
        except Blocked as blocked:
            self._audit.write(action, target, "blocked", blocked.rule, self._policy._spoken)
            raise
        self._audit.write(action, target, "allowed", "", self._policy._spoken)
        return run()

    def open(self, target):
        return self._do("open", target, lambda: self._policy.check_open(target), lambda: self._inner.open(target))

    def run(self, command):
        def check():
            self._policy.check_command(command)
            self._policy.count("run")
        return self._do("run", command, check, lambda: self._inner.run(command))

    def terminal(self, folder, command, title="Agent"):
        def check():
            if command:
                self._policy.check_command(command)
            self._policy.count("run")

        def run():
            pid = self._inner.terminal(folder, command, title)
            if pid:
                self._started.add(pid)
            return pid
        return self._do("terminal", f"{folder} > {command}", check, run)

    def stop_process_tree(self, pid):
        def check():
            if pid not in self._started:
                raise Blocked("place", "a process I didn't start", f"process {pid}")
        return self._do("stop", pid, check, lambda: self._inner.stop_process_tree(pid))

    def make_folder(self, path):
        return self._do("create", path, lambda: self._policy.check_change(path, "create"),
                        lambda: self._inner.make_folder(path))

    def recycle(self, path):
        return self._do("delete", path, lambda: self._policy.check_change(path, "delete"),
                        lambda: self._inner.recycle(path))

    def empty_recycle_bin(self):
        return self._do("empty recycle bin", "", lambda: self._policy.count("empty_bin"),
                        lambda: self._inner.empty_recycle_bin())

    def close_window(self, window):
        title = window.get("title", "") if isinstance(window, dict) else window
        return self._do("close", title, lambda: self._policy.count("close"), lambda: self._inner.close_window(window))

    def close_tabs(self, window, should_close):
        title = window.get("title", "") if isinstance(window, dict) else window
        return self._do("close tabs", title, lambda: self._policy.count("close"),
                        lambda: self._inner.close_tabs(window, should_close))

    def reuse_tab(self, url, words, navigate=True):
        return self._do("open", url, lambda: self._policy._check_from_web(url),
                        lambda: self._inner.reuse_tab(url, words, navigate=navigate))


if __name__ == "__main__":
    # python -m agent.guardrails verify   is the audit log intact? are the rules the released ones?
    # python -m agent.guardrails seal     (maintainers, when changing the rules on purpose) new fingerprint
    import sys
    root = Path(__file__).resolve().parent.parent
    if sys.argv[1:] == ["seal"]:
        SEAL.write_text(file_fingerprint() + "  agent/guardrails.py\n", encoding="utf-8")
        print(f"Sealed: {file_fingerprint()}")
        sys.exit(0)
    ok, message = verify(root / "logs" / "audit.jsonl")
    sealed, seal_message = integrity()
    print(message)
    print(seal_message)
    sys.exit(0 if ok and sealed else 1)
