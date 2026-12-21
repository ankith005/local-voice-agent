"""Start Shiro when you sign in to Windows: a shortcut in your Startup folder.

    python -m agent.tray --install-startup
    python -m agent.tray --remove-startup

The shortcut runs  .venv\\Scripts\\pythonw.exe -m agent.tray  in this folder. pythonw is
Python without a console window, so nothing pops up at sign-in.
"""
import os
import subprocess
from pathlib import Path

from agent.settings import ROOT

SHORTCUT_NAME = "Local Voice Agent.lnk"


def startup_folder():
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def shortcut_path():
    return startup_folder() / SHORTCUT_NAME


def pythonw(root=ROOT):
    return Path(root) / ".venv" / "Scripts" / "pythonw.exe"


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def install_script(link, target, workdir, arguments="-m agent.tray"):
    """The PowerShell that makes the shortcut (Windows' own WScript.Shell, no extra tools)."""
    return "; ".join([
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(link) + ")",
        "$s.TargetPath = " + _ps_quote(target),
        "$s.Arguments = " + _ps_quote(arguments),
        "$s.WorkingDirectory = " + _ps_quote(workdir),
        "$s.Description = " + _ps_quote("Local voice assistant (tray)"),
        "$s.Save()",
    ])


def install(root=ROOT, run=subprocess.run):
    target = pythonw(root)
    if not target.exists():
        return False, f"{target} is missing. Run this from the project folder after setup."
    link = shortcut_path()
    link.parent.mkdir(parents=True, exist_ok=True)
    result = run(["powershell", "-NoProfile", "-Command", install_script(link, target, root)],
                 capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0 or not link.exists():
        return False, f"Couldn't create the shortcut: {(result.stderr or '').strip() or 'unknown error'}"
    return True, f"Done. It will start when you sign in. (Shortcut: {link})"


def remove():
    link = shortcut_path()
    if not link.exists():
        return False, "It wasn't set to start at sign-in."
    link.unlink()
    return True, "Removed. It won't start at sign-in any more."
