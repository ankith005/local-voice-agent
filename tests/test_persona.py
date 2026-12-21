import yaml

from agent import persona
from agent.actions import DryRunSystem, Tools
from agent.settings import load_settings


def test_jarvis_by_default_with_the_story(settings):
    assert persona.name(settings) == "Jarvis"
    intro = persona.introduction(settings)
    assert intro.startswith("I'm Jarvis") and "no flying suit" in intro
    assert "movie AI" in " ".join(persona.prompt_lines(settings))


def test_a_renamed_assistant_skips_the_movie_story(settings):
    settings["assistant"] = {"name": "Max"}
    assert persona.introduction(settings).startswith("I'm Max") and "suit" not in persona.introduction(settings)
    lines = persona.prompt_lines(settings)
    assert lines[0] == "Your name is Max." and "not made by Anthropic" in lines[1] and len(lines) == 2


def test_rename_asks_saves_and_can_go_back(settings, tmp_path):
    class Real(DryRunSystem):
        dry_run = False
    asked = []
    tools = Tools(settings, system=Real(echo=False), confirm=lambda q: (asked.append(q), True)[1], root=tmp_path)
    assert tools.call("rename", {"name": "max"}).text.startswith("Got it, I'm Max now.")
    assert asked == ["Call me Max from now on?"]
    saved = yaml.safe_load((tmp_path / "added.local.yaml").read_text(encoding="utf-8"))
    assert saved["assistant"] == {"name": "Max"}
    assert tools.call("introduce", {}).text.startswith("I'm Max")
    assert tools.call("rename", {"name": "Max"}).text == "I'm already Max."
    assert tools.call("rename", {"name": "Jarvis"}).text == "Jarvis again. Good to be back."


def test_saved_name_loads(tmp_path):
    (tmp_path / "config.yaml").write_text("model: m\nassistant:\n  name: Jarvis\n", encoding="utf-8")
    (tmp_path / "added.local.yaml").write_text("assistant:\n  name: Max\n", encoding="utf-8")
    assert persona.name(load_settings(tmp_path)) == "Max"


def test_model_is_told_its_name(settings):
    from agent.core import Agent
    agent = Agent(settings, Tools(settings, system=DryRunSystem(echo=False)), client=None)
    assert "Your name is Jarvis." in agent.system_prompt()
