"""The voice loop with fakes: no microphone, speaker or models needed."""
import numpy as np

from agent.voice import loop
from agent.voice.loop import VoiceIO, spoken, strip_wake_words


def make_io(answers):
    said, shown = [], []
    answers = list(answers)
    io = VoiceIO(said.append, lambda: answers.pop(0) if answers else "", show=shown.append)
    return io, said, shown, answers


def test_strip_wake_words():
    assert strip_wake_words("Hey Jarvis, open android folder.") == "open android folder."
    assert strip_wake_words("jarvis open brave") == "open brave"
    assert strip_wake_words("Jarvis, who are you?") == "who are you?"
    assert strip_wake_words("open jarvis notes") == "open jarvis notes"   # only at the start


def test_spoken_shortens_paths_and_lists():
    assert spoken(r"Opened P:\Android\loadkom\backend in Explorer.") == "Opened backend in Explorer."
    listing = "android has 17 items: " + ", ".join(f"folder{n}" for n in range(1, 18))
    assert spoken(listing) == "android has 17 items: folder1, folder2, folder3, folder4, folder5, and 12 more, on screen."


def test_spoken_keeps_the_whole_introduction():
    from agent.persona import JARVIS_STORY
    assert spoken(JARVIS_STORY) == JARVIS_STORY          # the punchline is the point


def test_spoken_cuts_very_long_text_at_a_sentence():
    text = " ".join(f"This is sentence number {n} of a long answer." for n in range(40))
    out = spoken(text)
    assert out.endswith("answer. The rest is on screen.") and len(out) < 650


def test_confirm_by_voice():
    io, said, _, _ = make_io(["yes please"])
    assert io.confirm("May I look inside P:\\Android?") is True
    assert said == ["May I look inside Android?"]


def test_confirm_reasks_once_then_says_no():
    io, said, _, left = make_io(["purple", "banana"])
    assert io.confirm("Open it?") is False
    assert said[-1] == "Sorry, was that a yes or a no?" and left == []


def test_cancel_stops_the_task_and_silence_means_no():
    import pytest
    from agent.understand import Cancelled
    with pytest.raises(Cancelled):
        make_io(["never mind"])[0].confirm("Delete?")
    assert make_io([""])[0].confirm("Delete?") is False


def test_choose_reads_short_lists_and_takes_names_or_numbers():
    io, said, shown, _ = make_io(["the backend one"])
    assert io.choose("Which folder?", ["📁 webApp\\", "📁 backend\\"]) == 1
    assert said[0] == "Which folder? WebApp or backend?"
    assert "     2. 📁 backend\\" in shown
    assert make_io(["number two"])[0].choose("Which?", ["a b", "c d", "e f"]) == 1


def test_choose_long_list_is_on_screen_only():
    io, said, shown, _ = make_io(["seven"])
    assert io.choose("Which?", [f"item{n}" for n in range(1, 10)]) == 6
    assert said[0] == "Which? item1, item2, item3 and 6 more. Which one? They're on screen too."
    assert len(shown) == 1 + 9 + 2   # question, items, "you said", "→ item7"


def test_choose_cancel():
    import pytest
    from agent.understand import Cancelled
    with pytest.raises(Cancelled):
        make_io(["cancel"])[0].choose("Which?", ["a", "b"])


def test_ask_returns_words_or_nothing_on_cancel():
    assert make_io(["P drive android"])[0].ask("Where is it?") == "P drive android"
    import pytest
    from agent.understand import Cancelled
    with pytest.raises(Cancelled):
        make_io(["stop"])[0].ask("Where is it?")


# ---------------------------------------------------------------- the main loop

class FakeMic:
    def __init__(self):
        self.cleared = 0
    def frames(self):
        while True:
            yield np.zeros(1280, np.int16)
    def clear(self):
        self.cleared += 1


class FakeWake:
    name = "hey_jarvis"
    def __init__(self):
        self.count = 0
    def reset(self):
        pass
    def heard(self, frame):
        self.count += 1
        return self.count % 3 == 0   # "hears" it every third frame


class FakeSTT:
    def __init__(self, texts):
        self.texts = list(texts)
    def transcribe(self, audio):
        return self.texts.pop(0)


class FakeSpeaker:
    def __init__(self):
        self.said = []
    def say(self, text):
        self.said.append(text)


class FakeReply:
    def __init__(self, text):
        self.text, self.actions, self.route = text, [], "fast"


class FakeAgent:
    def __init__(self, tools):
        self.heard, self.tools = [], tools
    def handle(self, text):
        self.heard.append(text)
        if text.startswith("open"):
            ok = self.tools.confirm("Open it?")
            return FakeReply("Opened." if ok else "Okay, I won't.")
        return FakeReply(f"You said {text}")


class FakeTools:
    timers = []
    confirm = ask = choose = inform = None
    def use(self, confirm, ask, choose, inform):
        self.confirm, self.ask, self.choose, self.inform = confirm, ask, choose, inform


def test_loop_wake_listen_answer_goodbye(monkeypatch):
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: np.ones(8000, np.int16))
    tools, speaker, mic = FakeTools(), FakeSpeaker(), FakeMic()
    agent = FakeAgent(tools)
    stt = FakeSTT(["Hey Jarvis, what's up?", "open brave", "yes", "goodbye"])
    log = []
    loop.run(agent, tools, {"assistant": {"name": "Jarvis"}}, speaker, mic, FakeWake(), stt, log=log.append)
    assert agent.heard == ["what's up?", "open brave"]      # "Hey Jarvis" stripped; "yes" went to the question
    assert speaker.said == ["Jarvis here. I'm listening.", "You said what's up?", "Open it?", "Opened.", "Goodbye."]
    assert mic.cleared >= 5                                  # never hears itself
    assert any("you said: yes" in line for line in log)


def test_loop_push_to_talk_and_silence(monkeypatch):
    answers = iter([None, np.ones(8000, np.int16)])
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: next(answers))
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    tools, speaker = FakeTools(), FakeSpeaker()
    log = []
    loop.run(FakeAgent(tools), tools, {}, speaker, FakeMic(), None, FakeSTT(["bye"]), push_to_talk=True, log=log.append)
    assert "   (didn't catch anything)" in log and speaker.said[-1] == "Goodbye."
    assert "Press Enter" in log[0]


def test_permission_questions_switch_to_voice(tmp_path):
    from agent.actions import DryRunSystem, Tools
    tools = Tools({}, system=DryRunSystem(), confirm=lambda q: False, root=tmp_path)
    io, said, _, _ = make_io(["yes"])
    tools.use(io.confirm, io.ask, io.choose, io.inform)
    assert tools.permissions.request(tmp_path, "to list it") is True
    assert said and said[0].startswith("It stays on this PC. May I look inside")


def test_emojis_and_markdown_are_not_spoken():
    assert spoken("You're welcome! Have a great day and see you later! 🐕") == \
        "You're welcome! Have a great day and see you later!"
    assert spoken("**Done** ✅ opened `brave` 👍🏽 ❤️") == "Done opened brave"
    assert spoken("It costs ₹500, 20°C, 50% off") == "It costs ₹500, 20°C, 50% off"   # real symbols stay


def test_silence_gets_asked_again_once():
    io, said, _, _ = make_io(["", "number one"])
    assert io.choose("Which 'Android'?", ["P:\\Android", "P:\\Android\\App\\android"]) == 0
    assert said[1] == "Sorry, which one?"
    io, said, _, _ = make_io(["", "yes"])
    assert io.confirm("Open it?") is True


def test_short_answer_like_one_is_kept():
    from agent.voice.listen import record_utterance
    quiet, word = np.full(1280, 300, np.int16), np.full(1280, 6000, np.int16)
    frames = [word] * 2 + [quiet] * 15                          # "one": about 0.16 s loud
    assert record_utterance(iter(frames), noise_floor=400) is not None



def test_choices_are_spoken_like_a_person_not_read_out():
    from agent.voice.loop import natural_choices
    assert natural_choices("Which 'Android'?", ["P:\\Android", "P:\\Android\\App\\loadbazzar-mobile-app\\android"]) == \
        "Which Android? The one on the P drive or the one in loadbazzar mobile app?"
    assert natural_choices("Found P:\\Android. What would you like?",
                           ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"]) == \
        "Found Android. Should I open it in File Explorer, look inside it here, or open it in VS Code?"
    listing = ["📂 Open this folder in File Explorer", "💻 Open this folder in VS Code", "🖥 Open a terminal here",
               "App\\", "Bugs\\", "loadkom\\", "SS and Videos\\", "backend.zip", "⬆ Up one level"]
    spoken_list = natural_choices("In P:\\Android:", listing)
    assert spoken_list == "In Android there's App, Bugs, loadkom and 2 more. Which one? They're on screen too."
    for text in (spoken_list,):
        assert not any(f"{n}:" in text for n in range(1, 10))      # no "1: ..., 2: ..."
