"""24 Dec: a user who never changed anything had no config.local.yaml, and asking Jarvis to change
a setting led nowhere. Now every install has one, Jarvis says kindly where to change things (he
can't change his own settings), and the shipped files ask, politely, not to be edited."""
from pathlib import Path

import pytest

from agent import fastpath
from agent.actions import DryRunSystem, Tools
from agent.tools import MODEL_TOOLS, SYSTEM_PROMPT

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("said, topic", [
    ("change your settings", "settings"),
    ("lower your wake word threshold", "wake word threshold"),
    ("increase the wake word sensitivity", "wake word sensitivity"),
    ("make you more sensitive", "wake word sensitivity"),
    ("edit your config file", "config file"),
])
def test_asking_him_to_change_his_settings(said, topic):
    assert fastpath.match(said, {}) == ("own_settings", {"topic": topic})


@pytest.mark.parametrize("said", ["change the display settings", "open settings", "change your name to Max",
                                  "change your rules"])
def test_other_requests_are_not_caught(said):
    assert (fastpath.match(said, {}) or ("",))[0] != "own_settings"


def test_he_says_where_kindly(tmp_path):
    tools = Tools({"voice": {"wake_threshold": 0.4}}, system=DryRunSystem(echo=False), confirm=lambda q: True, root=tmp_path)
    wake = tools.call("own_settings", {"topic": "wake word sensitivity"}).text
    assert wake.startswith("I can't change my own settings, but you can")
    assert "config.local.yaml" in wake and "wake_threshold to 0.35" in wake and "it's 0.4 now" in wake
    assert "small request: please make changes only in that file, not in config.yaml" in wake
    other = tools.call("own_settings", {"topic": "voice"}).text
    assert "config.local.yaml" in other and "restart me" in other and "small request" in other
    assert not tools.system.done                                       # he changed nothing


def test_the_model_knows_too():
    assert any(t["function"]["name"] == "own_settings" for t in MODEL_TOOLS)
    assert "call own_settings" in SYSTEM_PROMPT and "Never edit config.yaml" in SYSTEM_PROMPT


def test_every_install_gets_its_own_settings_file():
    text = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    block = text[text.index("$LocalSettings = "):text.index("Ok 'made config.local.yaml")]
    assert "if (-not (Test-Path $LocalSettings))" in block                   # never overwritten
    assert "A small request: please make your changes here, not in config.yaml" in block
    assert text.index("$LocalSettings = ") < text.index("Step 7 ")


def test_shipped_files_ask_politely():
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    assert "A small request: please don't change this file. Put your changes in config.local.yaml" in config[:400]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "**A small request:** please make your changes in `config.local.yaml` only" in readme
    window = (ROOT / "scripts" / "setup_window.ps1").read_text(encoding="ascii")
    assert "@('Your settings', " in window
