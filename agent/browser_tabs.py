"""Reusing a browser tab that's already showing a site, instead of opening another one.

A program outside the browser can't see its tabs, but Windows tells us each browser window's
title, which is the title of the tab showing in it ("trimmers - Amazon.in - Google Chrome").
So: find a browser window showing the site, bring it to the front, and type the new address
into its address bar (Ctrl+L, the address, Enter), like you would. If no window shows the
site, or the window won't come to the front, the caller opens the page the normal way.
"""
import sys
import time

BROWSERS = {"chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "arc"}

# what a tab's title says for each site we search (case doesn't matter)
SITE_TITLES = {
    "youtube": ["youtube"],
    "amazon": ["amazon"],
    "google": ["google search"],
    "github": ["github"],
    "wikipedia": ["wikipedia"],
    "spotify": ["spotify"],
}


def find_tab(windows, words):
    """The first (frontmost) browser window whose visible tab's title has one of `words`."""
    for w in windows:
        title = w.get("title", "").lower()
        if w.get("process", "").lower() in BROWSERS and any(word in title for word in words):
            return w
    return None


def bring_to_front(hwnd):
    """True once the window is really in front (Windows can refuse)."""
    import ctypes  # noqa: PLC0415
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                          # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, 0)                       # a tap of Alt lets us take the focus
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(0x12, 0, 2, 0)
    for _ in range(10):
        time.sleep(0.05)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def type_address(hwnd, url):
    """Ctrl+L, the address, Enter, into the window in front. Stops if it loses the focus."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415
    user32 = ctypes.windll.user32

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class INPUT(ctypes.Structure):
        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_ubyte * 32)]
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    def press(vk, up=False):
        user32.keybd_event(vk, 0, 2 if up else 0, 0)

    press(0x11); press(0x4C); press(0x4C, True); press(0x11, True)          # Ctrl+L: the address bar
    time.sleep(0.12)
    if user32.GetForegroundWindow() != hwnd:
        return False
    keys = []
    for ch in url:
        for flags in (0x0004, 0x0004 | 0x0002):                              # KEYEVENTF_UNICODE (+ KEYUP)
            key = INPUT(type=1)
            key.ki = KEYBDINPUT(0, ord(ch), flags, 0, 0)
            keys.append(key)
    array = (INPUT * len(keys))(*keys)
    user32.SendInput(len(keys), array, ctypes.sizeof(INPUT))
    time.sleep(0.05)
    if user32.GetForegroundWindow() != hwnd:
        return False
    press(0x0D); press(0x0D, True)                                           # Enter
    return True


def reuse(windows, url, words, navigate=True):
    """Show `url` in a browser tab that already shows the site. True if done."""
    if sys.platform != "win32" or not words:
        return False
    tab = find_tab(windows, words)
    if not tab or not tab.get("hwnd"):
        return False
    try:
        if not bring_to_front(tab["hwnd"]):
            return False
        return True if not navigate else type_address(tab["hwnd"], url)
    except Exception:
        return False


# ---------------------------------------------------------------- closing tabs by what they show

class WindowsKeys:
    """The real keyboard and window title (Windows). Tests use a pretend browser instead."""

    def __init__(self, hwnd):
        import ctypes  # noqa: PLC0415
        self.user32, self.hwnd = ctypes.windll.user32, hwnd

    def alive(self):
        return bool(self.user32.IsWindow(self.hwnd))

    def in_front(self):
        return self.user32.GetForegroundWindow() == self.hwnd

    def title(self):
        import ctypes  # noqa: PLC0415
        n = self.user32.GetWindowTextLengthW(self.hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        self.user32.GetWindowTextW(self.hwnd, buf, n + 1)
        return buf.value

    def keys(self, *vks):
        for vk in vks:
            self.user32.keybd_event(vk, 0, 0, 0)
        for vk in reversed(vks):
            self.user32.keybd_event(vk, 0, 2, 0)
        time.sleep(0.22)                        # let the tab switch and the title update


CTRL, TAB, W, ONE = 0x11, 0x09, 0x57, 0x31


def close_tabs(window, should_close, max_steps=80):
    """Go through a browser window's tabs from the first (Ctrl+1, then Ctrl+Tab), closing
    those whose title `should_close` says yes to (Ctrl+W). A tab is only closed after its
    title has been read and checked. Returns the titles closed.

    Closing a tab shows the one to its right, so we don't move after a close. We stop when
    Ctrl+Tab wraps round to the first tab we kept, or the window closes, or it loses focus."""
    closed, first_kept, moved = [], None, False
    window.keys(CTRL, ONE)
    for _ in range(max_steps):
        if not window.alive() or not window.in_front():
            break
        title = window.title()
        if moved and first_kept is not None and title == first_kept:
            break                                           # round the whole window
        if should_close(title):
            window.keys(CTRL, W)
            closed.append(title)
            continue
        if first_kept is None:
            first_kept = title
        window.keys(CTRL, TAB)
        moved = True
    return closed


def tab_title(window_title):
    """'Kesariya - YouTube - Google Chrome' -> 'Kesariya - YouTube' (the page's own title)."""
    for suffix in (" - Google Chrome", " - Microsoft Edge", " - Brave", " — Mozilla Firefox", " - Mozilla Firefox",
                   " - Opera", " - Vivaldi"):
        if window_title.endswith(suffix):
            return window_title[: -len(suffix)]
    return window_title
