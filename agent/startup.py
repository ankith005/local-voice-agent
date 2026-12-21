"""Start Shiro when you sign in to Windows: a shortcut in your Startup folder.

    python -m agent.app --install-startup     (or the app's right-click menu)
    python -m agent.app --remove-startup

The shortcut runs  .venv\\Scripts\\pythonw.exe -m agent.app  in this folder. pythonw is
Python without a console window, so nothing pops up at sign-in.
"""
import os
import subprocess
from pathlib import Path

from agent.settings import ROOT

SHORTCUT_NAME = "Shiro.lnk"
OLD_NAMES = ("Local Voice Agent.lnk",)      # the tray version's shortcut, replaced by the app's
APP_ARGUMENTS = "-m agent.app"


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console flash from the app


def startup_folder():
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def shortcut_path():
    return startup_folder() / SHORTCUT_NAME


def pythonw(root=ROOT):
    return Path(root) / ".venv" / "Scripts" / "pythonw.exe"


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def icon_file(root=ROOT):
    return Path(root) / "assets" / "shiro.ico"


def install_script(link, target, workdir, arguments=APP_ARGUMENTS, icon=None):
    """The PowerShell that makes the shortcut (Windows' own WScript.Shell, no extra tools)."""
    lines = [
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(link) + ")",
        "$s.TargetPath = " + _ps_quote(target),
        "$s.Arguments = " + _ps_quote(arguments),
        "$s.WorkingDirectory = " + _ps_quote(workdir),
        "$s.Description = " + _ps_quote("Shiro, your local voice assistant"),
    ]
    if icon:
        lines.append("$s.IconLocation = " + _ps_quote(f"{icon},0"))
    return "; ".join(lines + ["$s.Save()"])


def install(root=ROOT, run=subprocess.run):
    target = pythonw(root)
    if not target.exists():
        return False, f"{target} is missing. Run this from the project folder after setup."
    link = shortcut_path()
    link.parent.mkdir(parents=True, exist_ok=True)
    for old in OLD_NAMES:
        (link.parent / old).unlink(missing_ok=True)
    icon = icon_file(root)
    script = install_script(link, target, root, icon=icon if icon.exists() else None)
    result = run(["powershell", "-NoProfile", "-Command", script],
                 capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW)
    if result.returncode != 0 or not link.exists():
        return False, f"Couldn't create the shortcut: {(result.stderr or '').strip() or 'unknown error'}"
    return True, f"Done. It will start when you sign in. (Shortcut: {link})"


def remove():
    link = shortcut_path()
    for old in OLD_NAMES:
        (link.parent / old).unlink(missing_ok=True)
    if not link.exists():
        return False, "It wasn't set to start at sign-in."
    link.unlink()
    return True, "Removed. It won't start at sign-in any more."
