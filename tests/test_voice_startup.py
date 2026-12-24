"""24 Dec: right after Jarvis started, "Hey Jarvis" was missed several times; once he had
woken up once, it was quick. Two causes: nothing was warmed up before "ready", and the
microphone queue (32 s) let the wake word check fall far behind, then threw away the NEWEST
audio when full. These tests keep both fixed."""
import queue
from pathlib import Path
import time

import numpy as np

from agent.app.brain import Brain
from agent.voice.audio import Microphone


def fake_mic(size=400):
    mic = Microphone.__new__(Microphone)            # no sound card needed
    mic._queue = queue.Queue(maxsize=size)
    return mic


def push(mic, value):
    mic._on_audio(np.full((1280, 1), value, dtype=np.int16), 1280, None, None)


def test_a_full_microphone_queue_drops_the_oldest_audio():
    mic = fake_mic(size=3)
    for value in (1, 2, 3, 4, 5):
        push(mic, value)
    kept = [int(mic._queue.get_nowait()[0]) for _ in range(3)]
    assert kept == [3, 4, 5]                           # the newest: what you just said


def test_skip_to_latest_keeps_the_last_frames():
    mic = fake_mic()
    for value in range(30):
        push(mic, value)
    assert mic.backlog() == 30
    assert mic.skip_to_latest(keep=4) == 26
    assert [int(mic._queue.get_nowait()[0]) for _ in range(4)] == [26, 27, 28, 29]


def test_listening_skips_ahead_when_it_falls_behind():
    lines = []
    brain = Brain({}, lambda *a, **k: None, log=lines.append)
    mic = fake_mic()
    for value in range(40):                           # 3.2 s waiting: it fell behind
        push(mic, value)

    class Wake:
        resets = 0
        def reset(self):
            self.resets += 1
    wake = Wake()
    brain._keep_up(mic, wake)
    assert mic.backlog() == 4 and wake.resets == 0     # skipped ahead, still able to hear
    assert any("skipped ahead" in line for line in lines)
    for value in range(8):                            # under a second behind: left alone
        push(mic, value)
    brain._keep_up(mic, wake)
    assert mic.backlog() == 12


def test_voice_is_warmed_up_before_he_says_ready():
    order = []

    class Part:
        def __init__(self, name):
            self.name = name
        def warm_up(self):
            order.append(self.name)

    class Broken:
        def warm_up(self):
            raise RuntimeError("no sound card")

    lines = []
    brain = Brain({}, lambda *a, **k: None, log=lines.append)
    brain.voice = {"wake": Part("wake"), "stt": Part("stt"), "speaker": Broken()}
    brain._warm_up_voice()
    assert order == ["wake", "stt"]                     # a broken part doesn't stop the rest
    assert any("warming up speaker skipped" in line for line in lines)
    assert any("Voice warmed up" in line for line in lines)


def test_warm_up_runs_before_the_greeting():
    source = (__import__("pathlib").Path(__file__).parents[1] / "agent" / "app" / "brain.py").read_text(encoding="utf-8")
    assert source.index("self._warm_up_voice()") < source.index('text=f"{name} here. "')
    assert "self._keep_up(mic, voice[\"wake\"])" in source


# ---- 24 Dec 12:09: deaf for over a minute, not even a near-miss in the log. openWakeWord's
# reset() never clears its voice check's memory; Jarvis now runs the check himself.
from collections import deque

from agent.voice.wake import WakeWord


class FakeModel:
    def __init__(self, scores):
        self.scores = list(scores)
        self.resets = 0
    def predict(self, frame):
        return {"hey_jarvis": self.scores.pop(0) if self.scores else 0.0}
    def reset(self):
        self.resets += 1


class FakeCheck:
    """The voice check: says how sure it is that someone is speaking."""
    def __init__(self, speech):
        self.speech = speech
        self.prediction_buffer = deque(maxlen=125)
        self.resets = 0
    def __call__(self, frame):
        self.prediction_buffer.append(self.speech)
    def reset_states(self):
        self.resets += 1


def wake_with(scores, speech):
    w = WakeWord.__new__(WakeWord)                   # no openWakeWord needed
    w.name, w.threshold, w.vad = "hey_jarvis", 0.4, 0.5
    w.model, w.voice_check = FakeModel(scores), FakeCheck(speech)
    w.last_note, w._blocked_at = "", -100.0
    return w


def test_reset_clears_the_voice_check_too():
    w = wake_with([], speech=0.9)
    for _ in range(10):
        w.score(None)
    w.reset()
    assert w.model.resets == 1 and w.voice_check.resets == 1 and not w.voice_check.prediction_buffer


def test_noise_without_speech_scores_zero():
    w = wake_with([0.3] * 10, speech=0.1)
    assert all(w.score(None, now=i) == 0.0 for i in range(10)) and w.last_note == ""


def test_a_stuck_voice_check_cannot_block_hey_jarvis_twice():
    w = wake_with([0.0] * 8 + [0.8, 0.0, 0.0, 0.9], speech=0.1)      # the check is stuck on "nobody"
    got, notes = [], []
    for i in range(12):
        got.append(w.score(None, now=100 + i))
        notes.append(w.last_note)
    assert got[8] == 0.0 and notes[8].startswith("voice check blocked the wake word (score 0.80")
    assert got[11] == 0.9                                              # the second clear try gets through
    assert w.voice_check.resets == 1 and notes[11].endswith("reset it")


def test_speech_lets_the_wake_word_through():
    w = wake_with([0.0] * 8 + [0.7], speech=0.9)
    assert [w.score(None, now=i) for i in range(9)][-1] == 0.7


# ---- 24 Dec 12:33: microphone access turned off in Windows: no message, and the chat stopped too.
from tests.test_app_brain import make, voice_parts, wait_for


class SilentMic:
    """Microphone access off: nothing comes at all."""
    def __init__(self):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *_):
        pass
    def frames(self, timeout=None):
        while True:
            time.sleep(timeout or 0.01)
            yield None
    def clear(self):
        pass


def test_typing_works_and_he_says_so_when_the_mic_sends_nothing(monkeypatch):
    voice = voice_parts([], wakes=0)
    voice["microphone"] = SilentMic
    brain, rec, agent, _ = make(voice=voice)
    monkeypatch.setattr(time, "monotonic", lambda real=time.monotonic: real() * 20)    # 3 s go by quickly
    brain.start()
    brain.send_text("hello")
    assert wait_for(lambda: agent.heard == ["hello"])                                 # the chat still answers
    assert wait_for(lambda: any("can't hear anything from the microphone" in n["text"] for n in rec.names("notice")))
    assert sum("can't hear anything" in n["text"] for n in rec.names("notice")) == 1    # once, not every frame
    brain.quit()


def test_digital_silence_from_a_real_mic_counts_and_recovery_is_announced():
    notices = []
    brain = Brain({}, lambda kind, **kw: notices.append(kw.get("text", "")), log=lambda line: None)
    brain._dead_since, brain._mic_warned = None, False
    mic = fake_mic()
    zeros, sound = np.zeros(1280, np.int16), np.full(1280, 300, np.int16)
    for t in range(5):
        brain._mic_health(mic, zeros, now=float(t))
    assert brain._mic_warned and any("can't hear anything" in n for n in notices)
    brain._mic_health(mic, sound, now=6.0)
    assert not brain._mic_warned and any("hear the microphone again" in n for n in notices)


def test_a_microphone_that_wont_open_doesnt_stop_him(monkeypatch):
    """24 Dec 12:38: mic access off before he started: PortAudioError, and he stopped listening."""
    from tests.test_app_brain import Mic
    voice = voice_parts([], wakes=0)
    tries = {"n": 0, "opened": 0, "closed": 0}

    def microphone():
        tries["n"] += 1
        if tries["n"] <= 2:
            raise OSError("Error opening InputStream: Unanticipated host error [MME error 1]")
        return Mic(tries)
    voice["microphone"] = microphone
    brain, rec, agent, _ = make(voice=voice)
    brain.mic_retry_seconds = 0.05
    brain.start()
    brain.send_text("hello")
    assert wait_for(lambda: agent.heard == ["hello"])                                  # typing works meanwhile
    assert wait_for(lambda: tries["opened"] == 1)                                     # tried again, and it opened
    assert wait_for(lambda: any("hear the microphone again" in n["text"] for n in rec.names("notice")))
    assert sum("can't hear anything" in n["text"] for n in rec.names("notice")) == 1
    brain.quit()


def test_a_new_headset_moves_listening_to_it(monkeypatch):
    """24 Dec, 2.12: a Bluetooth headset connected while he ran; he kept listening on the laptop mic."""
    from tests.test_app_brain import Mic
    refreshed = []
    monkeypatch.setattr("agent.voice.audio.refresh_devices", lambda: refreshed.append(1))
    voice = voice_parts([], wakes=0)
    counts = {"opened": 0, "closed": 0}
    voice["microphone"] = lambda: Mic(counts)
    brain, rec, agent, _ = make(voice=voice)
    brain.start()
    assert wait_for(lambda: counts["opened"] == 1)
    brain.mic_changed("Headset (boAt Rockerz 450)")
    brain._mic_change_at -= 2                                       # as if it settled
    assert wait_for(lambda: counts["opened"] == 2 and counts["closed"] == 1)
    assert refreshed == [1]
    assert wait_for(lambda: any(n["text"] == "Now listening on Headset (boAt Rockerz 450)." for n in rec.names("notice")))
    assert brain.voice["mic_name"] == "Headset (boAt Rockerz 450)"
    brain.quit()


def test_the_app_follows_microphones():
    source = (Path(__file__).parents[1] / "agent" / "app" / "ui.py").read_text(encoding="utf-8")
    assert "self.watch_microphones()" in source and "devices.microphones()" in source


# ---- a headset connects: he asks, then jumps (with a whoosh) and says so in the headset
LAPTOP, HEADSET = "Microphone (Realtek(R) Audio)", "Headset (boAt Rockerz 450)"


def headset_brain(monkeypatch, answers):
    from tests.test_app_brain import Mic
    jumps, found = [], []
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: np.ones(800, np.int16))
    monkeypatch.setattr("agent.voice.audio.refresh_devices", lambda: None)
    monkeypatch.setattr("agent.voice.audio.whoosh", lambda: jumps.append("whoosh"))
    monkeypatch.setattr("agent.voice.audio.find_input", lambda name: (found.append(name), 3)[1])
    voice = voice_parts(answers, wakes=0)
    counts = {"opened": 0, "closed": 0, "devices": []}

    def microphone(device=None):
        counts["devices"].append(device)
        return Mic(counts)
    voice["microphone"] = microphone
    voice["mic_name"] = LAPTOP
    brain, rec, agent, _ = make(voice=voice)
    brain.mic_changed(LAPTOP, [LAPTOP], initial=True)
    return brain, rec, voice, counts, jumps, found


def connect(brain, inputs, default):
    brain.mic_changed(default, inputs)
    brain._mic_change_at -= 2                                         # as if it settled


def test_yes_jumps_to_the_headset_with_a_whoosh(monkeypatch):
    brain, rec, voice, counts, jumps, found = headset_brain(monkeypatch, ["yes"])
    brain.start()
    assert wait_for(lambda: counts["opened"] == 1)
    connect(brain, [LAPTOP, HEADSET], HEADSET)
    assert wait_for(lambda: "I'm on your headset now. I'm with you, talk to me." in voice["speaker"].said)
    said = voice["speaker"].said
    assert said[0] == "I see your boAt Rockerz 450 just connected. Shall I move over to it?"
    assert jumps == ["whoosh"] and found[-1] == HEADSET and counts["devices"][-1] == 3   # the headset, by name
    assert brain.voice["mic_name"] == HEADSET
    brain.quit()


def test_no_stays_on_the_laptop_mic(monkeypatch):
    brain, rec, voice, counts, jumps, found = headset_brain(monkeypatch, ["no"])
    brain.start()
    assert wait_for(lambda: counts["opened"] == 1)
    connect(brain, [LAPTOP, HEADSET], HEADSET)                         # Windows switched to the headset
    assert wait_for(lambda: counts["opened"] == 2)
    assert jumps == [] and found == [LAPTOP] and counts["devices"][-1] == 3    # pinned to the laptop mic
    assert "I'm on your headset now. I'm with you, talk to me." not in voice["speaker"].said
    brain.quit()


def test_headset_removed_goes_back(monkeypatch):
    brain, rec, voice, counts, jumps, found = headset_brain(monkeypatch, ["yes"])
    brain.start()
    assert wait_for(lambda: counts["opened"] == 1)
    connect(brain, [LAPTOP, HEADSET], HEADSET)
    assert wait_for(lambda: counts["opened"] == 2)
    connect(brain, [LAPTOP], LAPTOP)
    assert wait_for(lambda: any(n["text"] == f"Your headset's gone, so I'm listening on {LAPTOP} again."
                                for n in rec.names("notice")))
    assert jumps == ["whoosh"]                                         # no question, no whoosh going back
    brain.quit()


def test_the_whoosh_sound():
    from agent.voice.audio import RATE, whoosh_samples
    s = whoosh_samples()
    assert 0.7 < s.size / RATE < 0.8 and s.dtype == np.int16 and 8000 < np.abs(s).max() <= 9000
    assert np.abs(s[:200]).max() < 1500                               # starts softly


def test_not_found_by_name_uses_the_microphone_that_just_appeared(monkeypatch):
    """24 Dec 13:28: Windows' name for the headset and the sound library's didn't match."""
    brain, rec, voice, counts, jumps, found = headset_brain(monkeypatch, ["yes"])
    monkeypatch.setattr("agent.voice.audio.find_input", lambda name: None)
    monkeypatch.setattr("agent.voice.audio.input_names", lambda: ["1: Microphone (Realtek(R) Audio) [MME]"])
    monkeypatch.setattr("agent.voice.audio.newest_input", lambda before: 7 if before else None)
    brain.start()
    assert wait_for(lambda: counts["opened"] == 1)
    connect(brain, [LAPTOP, HEADSET], HEADSET)
    assert wait_for(lambda: "I'm on your headset now. I'm with you, talk to me." in voice["speaker"].said)
    assert counts["devices"][-1] == 7
    brain.quit()


def test_a_note_about_bluetooth_mics(monkeypatch):
    brain, rec, voice, counts, jumps, found = headset_brain(monkeypatch, ["yes"])
    monkeypatch.setattr("agent.voice.devices.is_bluetooth", lambda name: True)
    brain.start()
    assert wait_for(lambda: counts["opened"] == 1)
    connect(brain, [LAPTOP, HEADSET], HEADSET)
    assert wait_for(lambda: any("Bluetooth headset mic" in n["text"] and "signal gets weak" in n["text"]
                                for n in rec.names("notice")))
    brain.quit()
