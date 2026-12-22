"""Closing tabs by stepping through them, tested on a pretend browser that behaves like Chrome."""
from agent.browser_tabs import close_tabs, find_tab, tab_title


class PretendChrome:
    def __init__(self, tabs, active=0):
        self.tabs, self.active, self.focused = list(tabs), active, True

    def alive(self):
        return bool(self.tabs)

    def in_front(self):
        return self.focused

    def title(self):
        return f"{self.tabs[self.active]} - Google Chrome"

    def keys(self, *vks):
        if vks == (0x11, 0x31):                     # Ctrl+1
            self.active = 0
        elif vks == (0x11, 0x09):                   # Ctrl+Tab, wraps round
            self.active = (self.active + 1) % len(self.tabs)
        elif vks == (0x11, 0x57):                   # Ctrl+W: the tab to the right shows (left if last)
            del self.tabs[self.active]
            self.active = min(self.active, len(self.tabs) - 1)


def youtube(title):
    return "youtube" in tab_title(title).lower()


def test_closes_every_youtube_tab_and_keeps_the_rest():
    chrome = PretendChrome(["Inbox - Gmail", "Kesariya - YouTube", "songs - YouTube", "trimmers - Amazon.in",
                            "Telugu comedy - YouTube"], active=3)
    closed = close_tabs(chrome, youtube)
    assert chrome.tabs == ["Inbox - Gmail", "trimmers - Amazon.in"]
    assert len(closed) == 3


def test_first_and_last_tabs_too():
    chrome = PretendChrome(["a - YouTube", "Inbox - Gmail", "b - YouTube"])
    close_tabs(chrome, youtube)
    assert chrome.tabs == ["Inbox - Gmail"]


def test_all_tabs_match_closes_the_window_and_stops():
    chrome = PretendChrome(["a - YouTube", "b - YouTube"])
    assert len(close_tabs(chrome, youtube)) == 2 and chrome.tabs == []


def test_nothing_matches_changes_nothing():
    chrome = PretendChrome(["Inbox - Gmail", "Docs"])
    assert close_tabs(chrome, youtube) == [] and chrome.tabs == ["Inbox - Gmail", "Docs"]


def test_except_keeps_only_those():
    chrome = PretendChrome(["Inbox - Gmail", "Kesariya - YouTube", "trimmers - Amazon.in"])
    close_tabs(chrome, lambda t: not youtube(t))
    assert chrome.tabs == ["Kesariya - YouTube"]


def test_stops_if_the_window_loses_focus():
    chrome = PretendChrome(["a - YouTube", "b - YouTube", "c - YouTube"])
    chrome.focused = False
    assert close_tabs(chrome, youtube) == [] and len(chrome.tabs) == 3     # never closes what it can't see


def test_titles():
    assert tab_title("Kesariya - YouTube - Google Chrome") == "Kesariya - YouTube"
    assert find_tab([{"process": "msedge", "title": "x - Amazon.in - Microsoft Edge", "hwnd": 1}], ["amazon"])
