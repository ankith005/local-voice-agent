import pytest

from agent.fastpath import match


@pytest.mark.parametrize("said, expected", [
    ("start work", ("run_mode", {"mode": "Work"})),
    ("start my work setup", ("run_mode", {"mode": "Work"})),
    ("Work mode please.", ("run_mode", {"mode": "Work"})),
    ("switch to normal use", ("run_mode", {"mode": "Normal use"})),
    ("open spotify", ("open_app", {"app": "spotify"})),
    ("open VS Code", ("open_app", {"app": "vs code"})),
    ("launch counter strike 2", ("launch_game", {"game": "counter strike 2"})),
    ("play valorant", ("launch_game", {"game": "valorant"})),
    ("open github", ("open_website", {"site": "github"})),
    ("set a timer for 10 minutes", ("set_timer", {"minutes": 10.0})),
    ("remind me in 25 minutes to stretch", ("set_timer", {"minutes": 25.0, "label": "stretch"})),
    # not listed: straight to find-or-ask, no model
    ("open brave", ("open_app", {"app": "brave"})),
    ("launch counter strike", ("launch_game", {"game": "counter strike"})),
    ("play endless space 2", ("launch_game", {"game": "endless space 2"})),
    ("open notion.so", ("open_website", {"site": "notion.so"})),
    ("play call of duty black ops", ("launch_game", {"game": "call of duty black ops"})),
])
def test_clear_commands_skip_the_model(settings, said, expected):
    assert match(said, settings) == expected


@pytest.mark.parametrize("said", [
    "start work and open claude dot ai",     # two things: the model handles it
    "open spotify and vs code",
    "lets play some games",
    "what port does my backend run on",
    "hi how are you",
    "open the door to the room upstairs please",   # too long to be a name
    "start brave",                           # "start" is for modes; unknown "start X" goes to the model
    "",
])
def test_everything_else_goes_to_the_model(settings, said):
    assert match(said, settings) is None


def test_full_stop_from_speech_recognition_does_not_stick_to_names(tmp_path):
    from agent.actions import DryRunSystem, Tools
    from agent.core import Agent
    seen = []
    class Spy(Tools):
        def call(self, name, args):
            seen.append((name, args))
            return super().call(name, args)
    settings = {"apps": {}, "games": {}, "sites": {}, "modes": {}, "model": "x",
                "agent": {"vscode_state": "", "shortcut_folders": []}}
    agent = Agent(settings, Spy(settings, system=DryRunSystem(echo=False), root=tmp_path), client=None)
    agent.handle("Open Android folder.")
    assert seen[0] == ("open_folder", {"path": "Android"})
