"""The agent loop, with a fake Ollama that answers from a script."""
from types import SimpleNamespace as NS

from agent.actions import DryRunSystem, Tools
from agent.core import Agent


def tool_call(name, **args):
    return NS(function=NS(name=name, arguments=args))


class ScriptedOllama:
    """Returns the queued replies in order and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent = []

    def chat(self, model, messages, tools, options, keep_alive, think=None):
        self.sent.append({"messages": list(messages), "tools": tools})
        content, calls = self.replies.pop(0)
        return NS(message=NS(content=content, tool_calls=calls))


def make_agent(settings, tmp_path, *replies, confirm=False):
    client = ScriptedOllama(*replies)
    system = DryRunSystem(echo=False)
    tools = Tools(settings, system=system, confirm=lambda q: confirm, root=tmp_path)
    return Agent(settings, tools, client), client, system


def test_fast_path_never_calls_the_model(settings, tmp_path):
    agent, client, system = make_agent(settings, tmp_path)
    reply = agent.handle("open spotify")
    assert reply.route == "fast" and reply.text == "Opening spotify."
    assert client.sent == [] and system.done == [("open", "spotify:")]


def test_model_picks_two_tools(settings, tmp_path):
    agent, client, system = make_agent(
        settings, tmp_path,
        ("", [tool_call("run_mode", mode="Work"), tool_call("open_website", site="claude.ai")]),
    )
    reply = agent.handle("start work plus claude dot ai")          # not split: the model picks both
    assert reply.route == "model"
    assert [a[0] for a in reply.actions] == ["run_mode", "open_website"]
    assert reply.text == "Starting Work. Opening claude."
    assert len(client.sent) == 1                      # action tools: no second model call
    prompt = client.sent[0]["messages"][0]["content"]
    assert "Games you can use: counter strike 2, valorant." in prompt


def test_two_commands_joined_by_and_run_one_after_the_other(settings, tmp_path):
    agent, client, system = make_agent(settings, tmp_path)
    reply = agent.handle("start work and open claude dot ai")
    assert [a[0] for a in reply.actions] == ["run_mode", "open_website"] and client.sent == []   # no model needed


def test_small_talk_is_answered_without_actions(settings, tmp_path):
    agent, _, system = make_agent(settings, tmp_path, ("Doing well, thanks!", []))
    reply = agent.handle("hi how are you")
    assert reply.text == "Doing well, thanks!" and reply.actions == [] and system.done == []


def test_information_tools_go_back_to_the_model(settings, tmp_path):
    notes = tmp_path / "teach"
    notes.mkdir()
    (notes / "ports.md").write_text("Backend runs on port 4000\n", encoding="utf-8")
    agent, client, _ = make_agent(
        settings, tmp_path,
        ("", [tool_call("search_notes", query="backend port")]),
        ("Your backend runs on port 4000.", []),
    )
    reply = agent.handle("what port does my backend run on")
    assert reply.text == "Your backend runs on port 4000."
    second = client.sent[1]
    assert second["tools"] is None                     # the answer step can't call more tools
    assert second["messages"][-1]["role"] == "tool"
    assert "port 4000" in second["messages"][-1]["content"]


def test_declined_web_search_does_nothing(settings, tmp_path):
    agent, _, system = make_agent(settings, tmp_path, ("", [tool_call("web_search", query="weather bengaluru")]))
    reply = agent.handle("whats the weather in bengaluru")
    assert reply.text == "OK, I won't search." and system.done == []


def test_model_picking_something_the_user_never_said_is_checked(settings, tmp_path):
    asked = []
    client = ScriptedOllama(("", [tool_call("launch_game", game="counter strike 2")]),
                            ("", [tool_call("launch_game", game="counter strike 2")]))
    system = DryRunSystem(echo=False)
    tools = Tools(settings, system=system, confirm=lambda q: (asked.append(q), False)[1], root=tmp_path)
    agent = Agent(settings, tools, client)

    reply = agent.handle("clode the game")                       # typo: the model guessed
    assert asked == ['You said "clode the game". Did you mean: launch counter strike 2?']
    assert system.done == [] and "won't" in reply.text and not reply.actions[0][2].ok

    asked.clear()
    agent.handle("i want to play counter strike")                # the user did say it: no question
    assert asked == [] and system.done == [("open", "steam://rungameid/730")]


def test_mentioned():
    from agent.core import mentioned
    assert mentioned("counter strike 2", "i wanna play counter strike")
    assert mentioned("vs code", "open visual studio code")
    assert mentioned("claude.ai", "open claude dot ai")
    assert mentioned("Work", "start my work setup")
    assert mentioned("spotify", "open spotfy")                   # speech slip
    assert not mentioned("counter strike 2", "open brave")
    assert not mentioned("counter strike 2", "clode the game")
