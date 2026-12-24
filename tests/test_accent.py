"""24 Dec: "Barsaat" came out as "berserk": Indian English, steered by the hint Whisper gets."""
from agent import fastpath
from agent.actions import DryRunSystem, Tools
from agent.voice import accent
from agent.voice.stt import hint_text


def test_auto_follows_the_windows_region():
    assert accent.resolve({}, region="IN") == "indian"
    assert accent.resolve({}, region="US") == "standard"
    assert accent.resolve({"voice": {"accent": "indian"}}, region="US") == "indian"
    assert accent.resolve({"voice": {"accent": "standard"}, "assistant": {"accent": "indian"}}, region="US") == "indian"
    assert accent.resolve({"voice": {"accent": "klingon"}}, region="IN") == "indian"       # unknown: auto


def test_the_indian_hint_comes_last():
    text = hint_text(["Spotify", "Steam"], accent="indian")
    assert text.endswith(accent.INDIAN_HINT) and "Barsaat" in text and "Spotify" in text
    assert "Barsaat" not in (hint_text(["Spotify"]) or "")


def test_saying_it(tmp_path):
    for said, choice in (("I speak Indian English", "indian"), ("I have an Indian accent", "indian"),
                         ("switch to normal English", "normal")):
        assert fastpath.match(said, {}) == ("set_accent", {"accent": choice})
    seen = []
    tools = Tools({}, system=DryRunSystem(echo=False), confirm=lambda q: True, root=tmp_path)
    tools.on_accent = seen.append
    assert tools.call("set_accent", {"accent": "indian"}).text.startswith("Got it, I'll listen for Indian English.")
    assert tools.settings["assistant"]["accent"] == "indian" and seen == ["indian"]
    assert "standard English" in tools.call("set_accent", {"accent": "normal"}).text
    assert not tools.call("set_accent", {"accent": "klingon"}).ok
