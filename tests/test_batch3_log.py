"""Batch 3, 24 Dec log: folders by drive, 'that folder', files, a greeting, apps that are websites."""
from urllib.parse import urlparse

import pytest

from agent import discover, fastpath
from agent.actions import DryRunSystem, Tools
from agent.understand import is_cancel


@pytest.mark.parametrize("said", [
    "Open PE Drive, then open Autorun folder, then open the daily launcher folder.",
    "Open p-drive, then open autorun folder and then open daily launcher folder.",
    "Open pdrive, then open autorun folder and then open daily launcher folder.",
])
def test_a_chain_starts_at_the_drive(said):
    assert fastpath.match(said, {}) == ("open_folder", {"path": "P:/autorun/daily launcher"})


def test_x_in_that_folder_ends_the_chain():
    said = "Open p-drive, then open autorun folder, then open day launcher in that folder."
    assert fastpath.match(said, {}) == ("open_folder", {"path": "P:/autorun/day launcher"})


def test_spoken_drive_letters():
    assert discover.clean_location("PE drive") == "P:\\"
    assert discover.drive_letters("open PE Drive") == "open p Drive"
    assert discover.drive_letters("peace") == "peace"


def test_misheard_cancel():
    assert is_cancel("Cancer.") and is_cancel("Kansan") and not is_cancel("cancer research")


def make(tmp_path, said=""):
    tools = Tools({"assistant": {"user": "Ankith"}, "apps": {}, "games": {}, "modes": {}, "routines": {},
                   "sites": {"spotify": "https://open.spotify.com"}},
                  system=DryRunSystem(echo=False), confirm=lambda q: True, root=tmp_path)
    tools.policy.new_request(said)
    return tools


def test_a_greeting_never_changes_your_name(tmp_path):
    tools = make(tmp_path, "Good afternoon")
    result = tools.call("set_user_name", {"name": "Ankit"})
    assert not result.ok and result.text == "I'll keep calling you Ankith." and tools.settings["assistant"]["user"] == "Ankith"
    tools = make(tmp_path, "call me Ravi")
    assert tools.call("set_user_name", {"name": "Ravi"}).ok


def test_folders_and_files(tmp_path):
    base = tmp_path / "Auto Run" / "daily-launcher"
    base.mkdir(parents=True)
    (tmp_path / "local-voice-agent").mkdir()
    (tmp_path / "local-voice-agent" / "README.md").write_text("# hi", encoding="utf-8")
    tools = make(tmp_path, "")
    tools.permissions.is_allowed = lambda p: True
    tools.current_folder = base
    assert tools.call("create_folder", {"name": "test", "inside": "that previous"}).text.startswith("Created the folder test")
    tools.confirm_sensitive = lambda q: True
    assert tools.call("delete_folder", {"name": "that"}).text.startswith("Moved test to the Recycle Bin")
    tools.current_folder = tmp_path / "local-voice-agent"
    opened = tools.call("open_folder", {"path": "readme file", "inside": "that"})
    assert opened.text == "Opening README.md." and ("open", str(tmp_path / "local-voice-agent" / "README.md")) in tools.system.done


def test_an_app_that_is_a_website(tmp_path, monkeypatch):
    tools = make(tmp_path, "open spotify")
    tools.shortcut_folders = []
    monkeypatch.setattr(tools, "_find_start_apps", lambda name: [])
    result = tools.call("open_app", {"app": "spotify"})
    assert result.ok and "spotify" in result.text.lower()
    opened = [urlparse(str(v)).hostname for kind, v in tools.system.done if kind == "open"]
    assert opened and opened[-1] == "open.spotify.com"          # the host itself, compared whole


def test_the_new_sites_are_there():
    import yaml
    from pathlib import Path
    sites = yaml.safe_load((Path(__file__).parents[1] / "config.yaml").read_text(encoding="utf-8"))["sites"]
    for name in ("gmail", "spotify", "netflix", "whatsapp", "linkedin", "chatgpt"):
        assert sites[name].startswith("https://"), name
