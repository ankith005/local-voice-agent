"""Runs the typed interface end to end (python -m agent), with a fake model and scripted typing.
This catches mistakes that unit tests of single parts miss, like a missing function."""
from types import SimpleNamespace as NS

import pytest

import agent.__main__ as cli


class FakeOllama:
    def chat(self, model, messages, tools, options, keep_alive, think=None):
        return NS(message=NS(content="Hello!", tool_calls=[]))


@pytest.fixture
def typed(monkeypatch, capsys):
    def run(*lines, argv=("--dry-run",)):
        answers = iter(lines)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
        cli.main(list(argv), client=FakeOllama())
        return capsys.readouterr().out
    return run


def test_typed_session(typed):
    out = typed("who are you", "hi", "exit")
    assert "is listening" in out
    assert "> I'm" in out and "(fast," in out       # the introduction, by the fast path
    assert "> Hello!" in out and "(model," in out   # small talk, by the model


def test_say_once(typed):
    out = typed(argv=("--dry-run", "--say", "hi"))
    assert "> Hello!" in out


def test_label_follows_a_rename(typed):
    out = typed("call yourself Max", "y", "hi", "exit")
    assert "max> Hello!" in out
