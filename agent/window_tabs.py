"""Tabs instead of new windows, for apps that have tabs (Windows only).

File Explorer (Windows 11): a folder opens as a new tab in the Explorer window you already
have: bring it to the front, Ctrl+T (new tab), Ctrl+L (address bar), type the path, Enter.
It checks the window is still in front before typing, and gives up (the caller then opens a
normal window) if anything looks wrong.

Terminals: a new tab in Windows Terminal (`wt -w 0 new-tab`) when it's installed. The tab
runs `cmd /k` with a marker in its command line, so its process can be found again and
"close the terminals you opened" still works.
"""
import shutil
import subprocess
import sys
import time
import uuid

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _explorer_windows():
    """hwnds of open File Explorer windows (class CabinetWClass), most recent first."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value == "CabinetWClass" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found


def open_in_explorer_tab(path):
    """Open `path` in a new tab of an open File Explorer window. True if it did."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes  # noqa: PLC0415

        from agent import browser_tabs  # noqa: PLC0415
        windows = _explorer_windows()
        if not windows:
            return False
        hwnd = windows[0]
        user32 = ctypes.windll.user32
        if not browser_tabs.bring_to_front(hwnd):
            return False
        time.sleep(0.15)
        user32.keybd_event(0x11, 0, 0, 0); user32.keybd_event(0x54, 0, 0, 0)       # Ctrl+T: new tab
        user32.keybd_event(0x54, 0, 2, 0); user32.keybd_event(0x11, 0, 2, 0)
        time.sleep(0.6)                                                            # the tab opens
        if user32.GetForegroundWindow() != hwnd:
            return False
        return browser_tabs.type_address(hwnd, str(path))
    except Exception:
        return False


def terminal_tab(folder, command, title):
    """A new Windows Terminal tab in `folder` running `command`. Returns the pid of the cmd
    in that tab (to close it later), 0 if it opened but the pid wasn't found, None if
    Windows Terminal isn't there (the caller opens a console window instead)."""
    if sys.platform != "win32" or not shutil.which("wt"):
        return None
    marker = f"jarvis-{uuid.uuid4().hex[:10]}"
    # a marker in the command line, to find this tab's process later. Not "rem": rem ignores
    # everything after it on the line, "& npm start" too, so the command never ran.
    inner = f"set JARVIS_TAB={marker}& title Jarvis - {title}" + (f" & {command}" if command else "")
    inner = inner.replace(";", "\\;")                     # ';' separates wt commands
    try:
        subprocess.Popen(["wt", "-w", "0", "new-tab", "-d", str(folder), "--title", f"Jarvis - {title}",
                          "cmd", "/k", inner], creationflags=NO_WINDOW)
    except OSError:
        return None
    for _ in range(6):                                    # find the cmd running in the new tab
        time.sleep(0.5)
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-CimInstance Win32_Process -Filter \"Name='cmd.exe' AND CommandLine LIKE "
                                  f"'%{marker}%'\").ProcessId"],
                                 capture_output=True, text=True, timeout=8, creationflags=NO_WINDOW).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            out = ""
        if out.splitlines() and out.splitlines()[0].strip().isdigit():
            return int(out.splitlines()[0])
    return 0
