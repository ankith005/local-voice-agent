"""Closing apps: 'close endless space 2' must close it, never launch it (seen in a real log)."""
from agent import fastpath
from agent.actions import DryRunSystem, Tools
from agent.core import Agent
from agent.voice.loop import GOODBYE

WINDOWS = [{"pid": 11, "process": "EndlessSpace2", "title": "Endless Space® 2"},
           {"pid": 12, "process": "Spotify", "title": "Spotify Premium"},
           {"pid": 13, "process": "pythonw", "title": "Jarvis"}]
SETTINGS = {"games": {"endless space 2": "steam://rungameid/392110"}, "apps": {}, "sites": {}, "modes": {},
            "agent": {"vscode_state": "", "shortcut_folders": []}, "model": "x"}


def tools(tmp_path, answers=(True,), windows=WINDOWS):
    answers = list(answers)
    system = DryRunSystem(echo=False, open_windows=windows)
    t = Tools(SETTINGS, system=system, confirm=lambda q: answers.pop(0) if answers else False,
              choose=lambda q, options: 0, root=tmp_path)
    return t, system


def test_fast_path_sends_close_words_to_close_app():
    for said, name in (("close endless space 2", "endless space 2"), ("Quit Spotify.", "spotify"),
                       ("exit the game endless space 2", "endless space 2"), ("shut down spotify", "spotify")):
        assert fastpath.match(said, SETTINGS) == ("close_app", {"app": name}), said
    assert fastpath.match("close it", SETTINGS) is None


def test_closes_the_matching_window_after_asking(tmp_path):
    t, system = tools(tmp_path)
    result = t.call("close_app", {"app": "endless space 2"})
    assert result.ok and "Closing Endless Space® 2" in result.text
    assert ("close", 11) in system.done


def test_says_no_and_nothing_closes(tmp_path):
    t, system = tools(tmp_path, answers=[False])
    assert "leave it open" in t.call("close_app", {"app": "spotify"}).text
    assert not [d for d in system.done if d[0] == "close"]


def test_not_open_and_never_closes_itself(tmp_path):
    t, system = tools(tmp_path)
    assert "don't see notepad open" in t.call("close_app", {"app": "notepad"}).text
    assert "say goodbye" in t.call("close_app", {"app": "jarvis"}).text
    assert not [d for d in system.done if d[0] == "close"]


class LaunchingModel:
    """A model that makes the real mistake from the log: launch for 'close'."""
    def chat(self, model, messages, tools=None, **kw):
        return {"message": {"content": "", "tool_calls": [
            {"function": {"name": "launch_game", "arguments": {"game": "endless space 2"}}}]}}


def test_guard_blocks_launching_when_asked_to_close(tmp_path):
    t, system = tools(tmp_path)
    agent = Agent(SETTINGS, t, LaunchingModel())
    reply = agent.handle("please stop endless space 2 now")   # not a fast-path phrase: goes to the model
    assert "won't launch" in reply.text
    assert not [d for d in system.done if d[0] == "open"]


def test_goodbye_only_as_the_whole_sentence():
    for bye in ("Goodbye.", "bye", "bye Jarvis", "quit", "exit", "see you later"):
        assert GOODBYE.match(bye), bye
    for not_bye in ("quit spotify", "exit the game", "goodbye song by someone"):
        assert not GOODBYE.match(not_bye), not_bye


def test_close_a_site_closes_its_tabs(tmp_path, monkeypatch):
    """24 Dec: "close YouTube", "close YouTube on Chrome" said "I don't see youtube open"."""
    from agent.actions import DryRunSystem, Tools
    from agent.settings import load_settings
    t = Tools(load_settings(), system=DryRunSystem(echo=False), confirm=lambda q: True, root=tmp_path)
    asked = []
    monkeypatch.setattr(t, "tool_close_tabs", lambda **kw: (asked.append(kw), t.tool_help())[1])
    for said in ("youtube", "YouTube on Chrome", "youtube on google chrome", "the gmail tabs"):
        t.call("close_app", {"app": said})
    assert asked == [{"site": "youtube"}, {"site": "youtube", "browser": "chrome"},
                     {"site": "youtube", "browser": "google chrome"}, {"site": "gmail"}]
    for app in ("notepad", "chrome", "vs code"):
        assert t._tabs_instead(app) is None                       # apps are still apps
