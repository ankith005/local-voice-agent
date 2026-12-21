"""The app's brain with fakes: typed chat, voice, questions, sleep, waiting for Ollama."""
import threading
import time

import numpy as np
import pytest

from agent.app.brain import Brain


class Result:
    def __init__(self, ok=True):
        self.ok, self.info = ok, False


class Reply:
    def __init__(self, text, actions=()):
        self.text, self.actions, self.route = text, list(actions), "fast"


class Tools:
    timers = []
    def use(self, confirm, ask, choose, inform):
        self.confirm, self.ask, self.choose, self.inform = confirm, ask, choose, inform


class Agent:
    def __init__(self, tools):
        self.tools, self.heard = tools, []
    def handle(self, text):
        self.heard.append(text)
        if text == "open brave":
            if self.tools.confirm("Add Brave?"):
                return Reply("Opened Brave.", [("open_app", {"name": "brave"}, Result())])
            return Reply("Okay, I won't.")
        if text == "open android folder":
            pick = self.tools.choose("Which folder?", ["backend", "webApp"])
            return Reply(f"Opened {['backend', 'webApp'][pick]}." if pick is not None else "Okay.")
        return Reply(f"You said {text}.")


class Mic:
    def __init__(self, counts):
        self.counts = counts
    def __enter__(self):
        self.counts["opened"] += 1
        return self
    def __exit__(self, *_):
        self.counts["closed"] += 1
    def frames(self):
        while True:
            time.sleep(0.002)
            yield np.zeros(1280, np.int16)
    def clear(self):
        pass


class Wake:
    def __init__(self, times=0):
        self.times = times
    def reset(self):
        pass
    def heard(self, frame):
        if self.times:
            self.times -= 1
            return True
        return False


class STT:
    def __init__(self, texts):
        self.texts = list(texts)
    def transcribe(self, audio):
        return self.texts.pop(0) if self.texts else ""


class Speaker:
    def __init__(self):
        self.said = []
    def say(self, text):
        self.said.append(text)


class Recorder:
    """Collects events; answers questions like a user clicking."""
    def __init__(self, answers=None):
        self.events, self.answers, self.brain = [], list(answers or []), None
    def __call__(self, name, **data):
        self.events.append((name, data))
        if name == "question" and self.answers:
            value = self.answers.pop(0)
            threading.Timer(0.01, self.brain.answer, (data["id"], value)).start()
    def names(self, name):
        return [d for n, d in self.events if n == name]


def wait_for(check, seconds=3):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture(autouse=True)
def fake_recording(monkeypatch):
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: np.ones(800, np.int16))


def make(answers=None, voice=None, agent_fails=0):
    rec = Recorder(answers)
    tools = Tools()
    agent = Agent(tools)
    tries = []
    def load_agent(settings, log):
        tries.append(1)
        if len(tries) <= agent_fails:
            raise ConnectionError("Ollama not running")
        return agent, tools
    def load_voice(settings, log):
        if voice is None:
            raise FileNotFoundError("no microphone")
        return voice
    brain = Brain({"assistant": {"name": "Shiro"}}, rec, load_agent, load_voice, log=lambda line: None, retry_seconds=0.01)
    rec.brain = brain
    return brain, rec, agent, tries


def test_typed_chat_without_voice():
    brain, rec, agent, _ = make()
    brain.start()
    assert wait_for(lambda: brain.state == "text-only")
    assert "Voice is off" in rec.names("notice")[0]["text"]
    brain.send_text("hello there")
    assert wait_for(lambda: any(r["text"] == "You said hello there." for r in rec.names("reply")))
    assert {"text": "hello there", "source": "chat"} in rec.names("heard")
    brain.quit()


def test_typed_question_answered_by_click():
    brain, rec, agent, _ = make(answers=[True, 1])
    brain.start()
    brain.send_text("open brave")
    assert wait_for(lambda: any(r["text"] == "Opened Brave." for r in rec.names("reply")))
    question = rec.names("question")[0]
    assert question["kind"] == "confirm" and question["text"] == "Add Brave?"
    assert rec.names("action")[0]["text"] == "✓ open_app(name='brave')"
    brain.send_text("open android folder")
    assert wait_for(lambda: any(r["text"] == "Opened webApp." for r in rec.names("reply")))
    assert rec.names("question")[1]["options"] == ["backend", "webApp"]
    brain.quit()


def test_quit_unblocks_a_waiting_question():
    brain, rec, agent, _ = make()     # nobody answers
    brain.start()
    brain.send_text("open brave")
    assert wait_for(lambda: rec.names("question"))
    brain.quit()
    brain.thread.join(2)
    assert not brain.thread.is_alive()


def test_waits_for_ollama_and_answers_typing_meanwhile():
    brain, rec, agent, tries = make(agent_fails=3)
    brain.send_text("are you there?")
    brain.start()
    assert wait_for(lambda: brain.state == "text-only")
    assert len(tries) == 4
    assert any("waiting for Ollama" in r["text"] for r in rec.names("reply"))
    assert agent.heard == []                       # the early message wasn't sent to a missing model
    brain.quit()


def voice_parts(texts, wakes):
    counts = {"opened": 0, "closed": 0}
    return {"speaker": Speaker(), "stt": STT(texts), "wake": Wake(wakes), "microphone": lambda: Mic(counts),
            "counts": counts}


def test_voice_command_is_shown_and_spoken():
    voice = voice_parts(["Hey Jarvis, open brave", "yes"], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: "Opened Brave." in voice["speaker"].said)
    assert agent.heard == ["open brave"]
    assert {"text": "open brave", "source": "voice"} in rec.names("heard")
    assert {"text": "yes", "source": "voice"} in rec.names("heard")       # the spoken answer shows too
    assert voice["speaker"].said[0] == "Add Brave?"                      # the question was spoken
    assert rec.names("question") == []                                   # not sent to the window
    brain.quit()


def test_typing_works_while_listening():
    voice = voice_parts([], wakes=0)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: brain.state == "listening")
    brain.send_text("hello")
    assert wait_for(lambda: agent.heard == ["hello"])
    assert voice["speaker"].said == []                                   # typed: not spoken
    brain.quit()


def test_sleep_closes_the_microphone_and_typing_still_works():
    voice = voice_parts(["go to sleep"], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: brain.state == "asleep")
    mic = voice["counts"]
    assert mic["opened"] == mic["closed"] == 1
    brain.send_text("still there?")
    assert wait_for(lambda: agent.heard == ["still there?"])
    brain.wake()
    assert wait_for(lambda: brain.state == "listening" and mic["opened"] == 2)
    brain.sleep()
    assert wait_for(lambda: brain.state == "asleep" and mic["closed"] == 2)
    brain.quit()


def test_goodbye_asks_the_app_to_close():
    brain, rec, agent, _ = make()
    brain.start()
    brain.send_text("goodbye")
    assert wait_for(lambda: rec.names("quit"))
    brain.thread.join(2)
    assert not brain.thread.is_alive()


def test_model_names_from_both_ollama_styles():
    from agent.app.brain import model_names
    assert model_names({"models": [{"name": "qwen3.5:4b"}, {"model": "llama3.2:3b"}]}) == {"qwen3.5:4b", "llama3.2:3b"}
    listing = type("L", (), {"models": [type("M", (), {"model": "qwen3.5:4b"})()]})()
    assert model_names(listing) == {"qwen3.5:4b"}


def test_missing_model_is_downloaded(monkeypatch):
    import sys
    import types
    pulled = []
    class Client:
        def list(self):
            return {"models": []}
        def pull(self, model):
            pulled.append(model)
    monkeypatch.setitem(sys.modules, "ollama", types.SimpleNamespace(Client=Client))
    monkeypatch.setattr("agent.core.Agent.warm_up", lambda self: None)
    from agent.app.brain import default_load_agent
    lines = []
    default_load_agent({"model": "qwen3.5:4b", "agent": {"vscode_state": "", "shortcut_folders": []}}, lines.append)
    assert pulled == ["qwen3.5:4b"] and lines[0].startswith("⬇ Downloading")


def test_typing_interrupts_a_recording_after_a_false_wake(monkeypatch):
    import agent.voice.listen as listen
    def slow_record(frames, **kw):          # like the real one: reads frames until it gives up
        for n, _ in enumerate(frames):
            if n > 5000:
                return None
        return None                          # the frames stopped: someone typed
    monkeypatch.setattr(listen, "record_utterance", slow_record)
    voice = voice_parts([], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: brain.state == "listening")
    brain.send_text("hello")
    assert wait_for(lambda: agent.heard == ["hello"], seconds=2)
    brain.quit()


def test_repeated_empty_wakes_suggest_a_higher_threshold(monkeypatch):
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: None)
    voice = voice_parts([], wakes=3)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: any("wake_threshold" in n["text"] for n in rec.names("notice")))
    assert not any("didn't catch" in n["text"] for n in rec.names("notice"))     # no spam
    brain.quit()


def test_microphone_test_reports_levels(monkeypatch):
    class LoudMic(Mic):
        def frames(self):
            n = 0
            while True:
                n += 1
                time.sleep(0.001)
                yield np.full(1280, 2000 if n % 3 else 100, np.int16)
    counts = {"opened": 0, "closed": 0}
    voice = {**voice_parts([], wakes=0), "microphone": lambda: LoudMic(counts), "mic_name": "Realtek Mic"}
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: brain.state == "listening")
    brain.test_microphone()
    assert wait_for(lambda: any("The microphone works" in n["text"] for n in rec.names("notice")))
    assert any("Testing Realtek Mic" in n["text"] for n in rec.names("notice"))
    brain.quit()


def test_silent_microphone_is_explained(monkeypatch):
    voice = {**voice_parts([], wakes=0), "mic_name": "Mic"}       # the fake Mic gives pure silence
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: brain.state == "listening")
    brain.test_microphone()
    assert wait_for(lambda: any("hear nothing at all" in n["text"] for n in rec.names("notice")), seconds=4)
    brain.quit()


def test_saying_the_wake_word_twice_gets_a_yes():
    voice = voice_parts(["Hey Jarvis.", "open brave", "yes"], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: agent.heard == ["open brave"])
    assert voice["speaker"].said[0] == "Yes?"
    states = [d["value"] for d in rec.names("state")]
    assert "hearing" in states and states.index("hearing") < states.index("thinking")
    brain.quit()
