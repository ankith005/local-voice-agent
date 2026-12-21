"""Finding apps and games on disk, so the user doesn't have to type full paths.

- `find_shortcuts`: Start menu and Desktop shortcuts whose name matches (most installed
  apps and games, from any store or a plain folder install, have one).
- `spoken_folder`: turns "d drive games minecraft" into D:\\Games\\Minecraft by walking
  the real folders one level at a time (for voice, where nobody says backslashes).
- `programs_in`: the likely programs inside a folder, skipping uninstallers, setups,
  crash reporters and the like, best guesses first.
"""
import difflib
import os
import re
import string
import sys
from pathlib import Path

PROGRAM_TYPES = {".exe", ".lnk", ".url", ".bat", ".cmd"}
NOT_THE_MAIN_PROGRAM = re.compile(
    r"unins|uninstall|setup|install|update|patch|crash|report|redist|vc_?redist|directx|dxsetup|"
    r"helper|elevat|cef|webhelper|service|benchmark|config|eac|easyanticheat|battleye|dotnet|vcredist",
    re.I,
)
SPOKEN_FILLER = {"in", "the", "folder", "slash", "backslash", "inside", "under", "on", "it's", "its", "is", "at", "my"}


def squash(text):
    """Lowercase letters and digits only: 'Counter-Strike 2' -> 'counterstrike2'."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def similarity(a, b):
    a, b = squash(a), squash(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.85
    return difflib.SequenceMatcher(None, a, b).ratio()


# ---------------------------------------------------------------- shortcuts

def default_shortcut_folders():
    if sys.platform != "win32":
        return []
    env = os.environ.get
    folders = [
        Path(env("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(env("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        Path(env("USERPROFILE", "")) / "Desktop",
        Path(env("PUBLIC", "C:/Users/Public")) / "Desktop",
        Path(env("USERPROFILE", "")) / "OneDrive/Desktop",
    ]
    return [f for f in folders if str(f) not in ("", ".") and f.exists()]


def find_shortcuts(name, folders, limit=5):
    """[(shortcut_name, path)] that match `name`, best first."""
    found = {}
    for folder in folders:
        for path in Path(folder).rglob("*"):
            if path.suffix.lower() not in {".lnk", ".url"} or NOT_THE_MAIN_PROGRAM.search(path.stem):
                continue
            score = similarity(name, path.stem)
            if score >= 0.75:
                found.setdefault(path.stem.lower(), (score, path.stem, path))
    best = sorted(found.values(), key=lambda f: -f[0])[:limit]
    return [(stem, path) for _, stem, path in best]


# ---------------------------------------------------------------- spoken folders

def _drive_root(letter):
    return Path(f"{letter.upper()}:\\")


def _child_folders(folder):
    try:
        return [d for d in folder.iterdir() if d.is_dir()]
    except OSError:
        return []


def spoken_folder(text, drive_root=None):
    """Turn a spoken location ('d drive games minecraft', 'C:\\Games') into an existing
    folder, or None. Folder names may be several words ('program files')."""
    text = str(text).strip().strip('"').strip()
    if Path(text).is_dir():
        return Path(text)
    m = re.match(r"^\s*([a-z])\s*(?:drive|colon|:)[\s\\/]*(.*)$", text, re.I)
    if not m:
        return None
    current = Path((drive_root or _drive_root)(m.group(1)))
    if not current.exists():
        return None
    words = [w for w in re.split(r"[\s\\/]+", m.group(2).lower()) if w and w not in SPOKEN_FILLER]

    i = 0
    while i < len(words):
        children = _child_folders(current)
        by_name = {squash(d.name): d for d in children}
        step = None
        for j in range(len(words), i, -1):  # longest run of words first: "program files"
            joined = "".join(squash(w) for w in words[i:j])
            if joined in by_name:
                step = (by_name[joined], j)
                break
        if step is None:  # small speech-recognition slip: "minecraf" -> "Minecraft"
            close = difflib.get_close_matches(squash(words[i]), list(by_name), n=1, cutoff=0.8)
            if not close:
                return None
            step = (by_name[close[0]], i + 1)
        current, i = step
    return current


# ---------------------------------------------------------------- programs in a folder

def programs_in(folder, name="", max_depth=3, limit=6):
    """Likely main programs inside `folder`, best first: name match, then size."""
    folder = Path(folder)
    found = []
    base_depth = len(folder.parts)
    for root, dirs, files in os.walk(folder):
        if len(Path(root).parts) - base_depth >= max_depth:
            dirs[:] = []
        for file in files:
            path = Path(root) / file
            if path.suffix.lower() not in PROGRAM_TYPES or NOT_THE_MAIN_PROGRAM.search(path.stem):
                continue
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            found.append((similarity(name, path.stem) if name else 0.0, size, path))
    found.sort(key=lambda f: (-f[0], -f[1]))
    return [path for _, _, path in found[:limit]]
