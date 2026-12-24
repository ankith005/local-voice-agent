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
        if text == "open notepad":
            return Reply("Opened Notepad.", [("open_app", {"name": "notepad"}, Result())])
        if text in getattr(self, "replies", {}):
            return Reply(self.replies[text])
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
    brain = Brain({"assistant": {"name": "Jarvis"}}, rec, load_agent, load_voice, log=lambda line: None, retry_seconds=0.01)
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
    assert rec.names("action")[0]["text"] == "✓ open app: brave"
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
    cards = rec.names("question")                                        # clickable too, but answered aloud
    assert [c["voice"] for c in cards] == [True] and cards[0]["id"] is None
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
    # the false wake has happened, so the slow recording is underway ("listening" before it lasts
    # only a few ms: too short to see on Windows, whose sleep steps are about 15 ms)
    assert wait_for(lambda: voice["wake"].times == 0, seconds=5)
    brain.send_text("hello")
    assert wait_for(lambda: agent.heard == ["hello"], seconds=3)
    brain.quit()


def test_repeated_empty_wakes_suggest_a_higher_threshold(monkeypatch):
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: None)
    voice = voice_parts([], wakes=3)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: any("wake_threshold" in n["text"] for n in rec.names("notice")))
    note = next(n["text"] for n in rec.names("notice") if "wake_threshold" in n["text"])
    assert "say what you want right after it" in note and "it's 0.40 now; try 0.50" in note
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


def test_cancel_button_on_a_chat_question_stops_the_task():
    from agent.app.brain import CANCEL_ANSWER
    brain, rec, agent, _ = make()
    brain.start()
    brain.send_text("open brave")
    assert wait_for(lambda: rec.names("question"))
    brain.answer(rec.names("question")[0]["id"], CANCEL_ANSWER)
    assert wait_for(lambda: any(r["text"] == "OK, I've stopped that." for r in rec.names("reply")))
    brain.quit()


def test_typing_while_a_chat_question_waits_answers_it():
    brain, rec, agent, _ = make()
    brain.start()
    brain.send_text("open android folder")
    assert wait_for(lambda: rec.names("question"))
    brain.send_text("webApp")                       # typed, not clicked
    assert wait_for(lambda: any(r["text"] == "Opened webApp." for r in rec.names("reply")))
    assert rec.names("answered")
    brain.quit()


def test_follow_up_without_the_wake_word():
    """Say "Hey Jarvis" once, then keep going until "that's it". After something is done he
    asks "Anything else?", then varies it."""
    voice = voice_parts(["open notepad", "open notepad", "open notepad", "no, that's it"], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: "Okay." in voice["speaker"].said)
    assert agent.heard == ["open notepad", "open notepad", "open notepad"]
    prompts = [t for t in voice["speaker"].said if t in ("Anything else?", "What next?", "Anything more?")]
    assert prompts == ["Anything else?", "What next?", "Anything more?"]
    assert not any(r["text"] == "Anything else?" for r in rec.names("reply"))     # a note, not a chat message
    brain.quit()


def test_follow_up_after_a_chat_just_listens():
    """23 Dec: "I'm running smoothly on your laptop. How about you?" then "Anything else?"."""
    voice = voice_parts(["how are you", "i'm good", "that's it"], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    agent.replies = {"how are you": "I'm running smoothly on your laptop. How about you?",
                     "i'm good": "Glad to hear it."}
    brain.start()
    assert wait_for(lambda: "Okay." in voice["speaker"].said)
    assert agent.heard == ["how are you", "i'm good"]          # "I'm good" answered his question
    assert "Anything else?" not in voice["speaker"].said        # a chat: he just listens
    brain.quit()


def test_follow_up_prompt():
    from agent.app.brain import follow_up_prompt
    assert follow_up_prompt("How about you?", True, 0) is None          # his own question waits
    assert follow_up_prompt("It's 3 pm.", False, 0) is None             # an answer: just listen
    assert follow_up_prompt("Opened Notepad.", True, 0) == "Anything else?"
    assert follow_up_prompt("Opened Notepad.", True, 1) == "What next?"


def test_follow_up_ends_quietly_on_silence_and_can_be_turned_off():
    voice = voice_parts(["open notepad"], wakes=1)                    # then nothing more is said
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: voice["speaker"].said.count("Anything else?") == 1)
    assert wait_for(lambda: brain.state == "listening")
    assert agent.heard == ["open notepad"] and "Okay." not in voice["speaker"].said
    brain.quit()
    voice = voice_parts(["open notepad"], wakes=1)
    brain, rec, agent, _ = make(voice=voice)
    brain.settings["voice"] = {"follow_up": False}
    brain.start()
    assert wait_for(lambda: agent.heard == ["open notepad"])
    time.sleep(0.1)
    assert "Anything else?" not in voice["speaker"].said
    brain.quit()


def test_done_phrases():
    from agent.app.brain import FOLLOW_UP_DONE
    for words in ("no", "No.", "nope", "nothing else", "that's it", "that's all", "thanks", "thank you",
                  "no thanks", "I'm done", "yes, that's it", "that's it Jarvis", "no, that's it", "nope, nothing"):
        assert FOLLOW_UP_DONE.match(words), words
    for words in ("open youtube", "no, open the other one", "thanks, now open spotify"):
        assert not FOLLOW_UP_DONE.match(words), words


class ScoredWake:
    """A wake detector that gives scores, like openWakeWord."""
    threshold = 0.33
    def __init__(self, scores):
        self.scores = list(scores)
    def score(self, frame):
        return self.scores.pop(0) if self.scores else 0.0
    def reset(self):
        pass


def test_two_near_misses_wake_it_up():
    from agent.app.brain import Brain
    lines = []
    brain = Brain({}, lambda *a, **k: None, log=lines.append)
    wake = ScoredWake([0.25, 0.0, 0.28])
    assert brain._woke(wake, None, now=10.0) is False            # first try: almost
    assert brain._woke(wake, None, now=10.5) is False
    assert brain._woke(wake, None, now=13.0) is True             # second try within 10 s
    assert any("almost heard" in line for line in lines) and any("second try" in line for line in lines)


def test_far_apart_near_misses_do_not():
    from agent.app.brain import Brain
    brain = Brain({}, lambda *a, **k: None, log=lambda line: None)
    wake = ScoredWake([0.25, 0.25])
    assert brain._woke(wake, None, now=10.0) is False
    assert brain._woke(wake, None, now=30.0) is False            # 20 s later: a new first try
    assert brain._woke(ScoredWake([0.9]), None, now=31.0) is True


def test_transcriber_falls_back_without_hotwords():
    from agent.voice.stt import Transcriber
    calls = []
    class OldWhisper:
        def transcribe(self, audio, **options):
            calls.append(options)
            if "hotwords" in options:
                raise TypeError("unexpected keyword argument 'hotwords'")
            return [type("S", (), {"text": " Open WhatsApp."})()], None
    stt = Transcriber.__new__(Transcriber)
    stt.model, stt.beam_size, stt.hotwords_supported = OldWhisper(), 3, True
    stt.set_hints(["WhatsApp", "loadkom"])
    assert stt.transcribe(np.zeros(1600, np.int16)) == "Open WhatsApp."
    assert calls[0]["hotwords"] == "WhatsApp, loadkom" and calls[0]["beam_size"] == 3
    assert "hotwords" not in calls[1] and stt.hotwords_supported is False


def test_wake_scores_from_the_24_dec_log():
    """Real tries scored 0.26 to 0.98 and half were missed at 0.5; normal talk stayed under 0.25."""
    from agent.voice.__main__ import voice_settings
    assert voice_settings({})["wake_threshold"] == 0.4
    brain = Brain({}, lambda *a, **k: None, log=lambda line: None)

    class Wake(ScoredWake):
        threshold = 0.4
    assert brain._woke(Wake([0.44]), None, now=1.0) is True              # 11:25:39 and 11:40:49: missed before
    brain = Brain({}, lambda *a, **k: None, log=lambda line: None)
    talk = Wake([0.1, 0.18, 0.22, 0.05])
    assert not any(brain._woke(talk, None, now=50.0 + i * 3) for i in range(4))   # a near-miss alone never wakes
    brain = Brain({}, lambda *a, **k: None, log=lambda line: None)
    tries = Wake([0.26, 0.30])                                           # 11:25:14, then again 8 s later
    assert brain._woke(tries, None, now=14.0) is False and brain._woke(tries, None, now=22.0) is True
