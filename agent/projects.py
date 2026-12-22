"""Looking at a project folder to see how it starts and whether it's a git repo.

Every file is checked with `readable(path)` first (see permissions.py), so the agent
only reads what the user allowed. Nothing here runs anything or goes online: git info
comes from the project's own .git folder.
"""
import configparser
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

from agent.discover import similarity, squash

SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "build", ".next", "target", "bin", "obj",
             "Windows", "Program Files", "Program Files (x86)", "ProgramData", "AppData", "System Volume Information"}


def detect(folder, readable):
    """{"type", "commands": [...], "git": {...} or None} for a project folder."""
    folder = Path(folder)

    def has(name):
        path = folder / name
        return readable(path) and path.exists()

    info = {"type": None, "commands": [], "git": None}

    if has("package.json"):
        info["type"] = "Node"
        try:
            scripts = json.loads((folder / "package.json").read_text(encoding="utf-8")).get("scripts") or {}
        except (OSError, ValueError):
            scripts = {}
        runner = "pnpm" if has("pnpm-lock.yaml") else "yarn" if has("yarn.lock") else "bun" if has("bun.lockb") else "npm"
        for script in ("dev", "start", "serve", "develop", "watch"):
            if script in scripts:
                info["commands"].append(f"{runner} start" if script == "start" else f"{runner} run {script}")
    elif has("manage.py"):
        info["type"] = "Django"
        info["commands"].append("python manage.py runserver")
    elif has("docker-compose.yml") or has("compose.yaml"):
        info["type"] = "Docker"
        info["commands"].append("docker compose up")
    elif has("main.py") or has("app.py"):
        info["type"] = "Python"
        info["commands"].append("python main.py" if has("main.py") else "python app.py")
    elif has("build.gradle") or has("build.gradle.kts"):
        info["type"] = "Android/Gradle"

    if has(".git"):
        info["git"] = git_info(folder / ".git")
    return info


def web_url(remote):
    """git@github.com:me/repo.git or https://github.com/me/repo.git -> https://github.com/me/repo"""
    remote = (remote or "").strip()
    m = re.match(r"^(?:git@|ssh://git@)([^:/]+)[:/](.+?)(?:\.git)?/?$", remote)
    if m:
        return f"https://{m.group(1)}/{m.group(2)}"
    m = re.match(r"^https?://(?:[^@/]+@)?([^/]+)/(.+?)(?:\.git)?/?$", remote)
    if m:
        return f"https://{m.group(1)}/{m.group(2)}"
    return None


def _ago(seconds):
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = int(seconds // size)
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


def git_info(git_dir, now=None):
    """Remote web URL and the last commit, read from the .git folder."""
    git_dir = Path(git_dir)
    info = {"url": None, "host": None, "last_commit": None}
    config = configparser.ConfigParser(strict=False)
    try:
        config.read(git_dir / "config", encoding="utf-8")
        url = web_url(config.get('remote "origin"', "url", fallback=""))
        if url:
            info["url"] = url
            info["host"] = urllib.parse.urlparse(url).netloc
    except configparser.Error:
        pass
    try:
        last = (git_dir / "logs" / "HEAD").read_text(encoding="utf-8", errors="ignore").strip().splitlines()[-1]
        meta, _, message = last.partition("\t")
        stamp = int(meta.split()[-2])
        message = re.sub(r"^(commit(?: \([^)]*\))?|merge [^:]*|pull[^:]*|checkout|reset[^:]*):\s*", "", message)
        info["last_commit"] = {"ago": _ago((now or time.time()) - stamp), "message": message.strip()}
    except (OSError, IndexError, ValueError):
        pass
    return info


# ---------------------------------------------------------------- finding project folders

def find_folders(name, roots, max_depth=4, limit=6, min_score=0.85):
    """Folders under `roots` whose name matches `name`, best first. A lower `min_score`
    tolerates typos ("wenapp" ~ "webApp"); use it when searching a small, known place."""
    wanted = squash(name)
    if not wanted:
        return []
    found = []
    for root in roots:
        root = Path(root)
        base = len(root.parts)
        for current, dirs, _ in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith((".", "$"))]
            if len(Path(current).parts) - base >= max_depth:
                dirs[:] = []
            for d in dirs:
                score = similarity(name, d, by_sound=True)
                if score >= min_score:
                    found.append((score, Path(current) / d))
    found.sort(key=lambda f: (-f[0], len(str(f[1]))))
    if found and found[0][0] == 1.0:  # exact name matches exist: ignore the fuzzy ones
        found = [f for f in found if f[0] == 1.0]
    unique = list(dict.fromkeys(p for _, p in found))
    return unique[:limit]


def vscode_state_file():
    if sys.platform != "win32":
        return None
    return Path(os.environ.get("APPDATA", "")) / "Code" / "User" / "globalStorage" / "state.vscdb"


def _uri_to_path(uri):
    path = urllib.parse.unquote(urllib.parse.urlparse(uri).path)
    if re.match(r"^/[a-zA-Z]:", path):  # /p:/Personal project -> p:/Personal project
        path = path[1:]
    return Path(path)


def vscode_recent(state_file):
    """(folders, problem): folders recently opened in VS Code, newest first, and if none
    were found, why. Reads a temporary copy of VS Code's database (it's locked while VS
    Code runs), then falls back to storage.json next to it."""
    state_file = Path(state_file)
    folders, problem = [], None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "state.vscdb"
            shutil.copy2(state_file, copy)
            for extra in ("-wal", "-shm"):  # recent changes may still be in these side files
                side = state_file.with_name(state_file.name + extra)
                if side.exists():
                    shutil.copy2(side, copy.with_name(copy.name + extra))
            con = sqlite3.connect(copy, timeout=2)
            try:
                row = con.execute("SELECT value FROM ItemTable WHERE key = 'history.recentlyOpenedPathsList'").fetchone()
            finally:
                con.close()
        if row:
            for entry in json.loads(row[0]).get("entries", []):
                uri = entry.get("folderUri", "")
                if uri.startswith("file://"):
                    folders.append(_uri_to_path(uri))
        else:
            problem = "its recent-folders list is empty"
    except (sqlite3.Error, OSError, ValueError) as e:
        problem = f"{type(e).__name__}: {e}"

    storage = state_file.with_name("storage.json")
    if not folders and storage.exists():  # older VS Code, or the database couldn't be read
        try:
            text = storage.read_text(encoding="utf-8", errors="ignore")
            for uri in re.findall(r'"(file:///[^"]+)"', text):
                path = _uri_to_path(uri)
                if path not in folders:
                    folders.append(path)
        except OSError as e:
            problem = f"{problem}; storage.json: {e}" if problem else str(e)
    return folders, (None if folders else problem or "no folders found")


def vscode_recent_folders(state_file):
    return vscode_recent(state_file)[0]


def subfolders(folder):
    """Visible subfolders of `folder`, sorted, skipping system and hidden ones."""
    try:
        children = [d for d in Path(folder).iterdir() if d.is_dir()]
    except OSError:
        return []
    return sorted((d for d in children if d.name not in SKIP_DIRS and not d.name.startswith((".", "$"))),
                  key=lambda d: d.name.lower())


PROJECT_MARKERS = ("package.json", "manage.py", "docker-compose.yml", "compose.yaml", "main.py", "app.py",
                   "pyproject.toml", "requirements.txt", "build.gradle", "build.gradle.kts", "pom.xml",
                   "Cargo.toml", "go.mod", ".git", "README.md")


def looks_like_project(folder, readable):
    folder = Path(folder)
    return any(readable(folder / m) and (folder / m).exists() for m in PROJECT_MARKERS) or \
        any(readable(f) and f.suffix in {".sln", ".csproj"} for f in _files(folder))


def _files(folder):
    try:
        return [f for f in Path(folder).iterdir() if f.is_file()]
    except OSError:
        return []
