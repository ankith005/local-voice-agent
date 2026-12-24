"""24 Dec: right after Jarvis started, "Hey Jarvis" was missed several times; once he had
woken up once, it was quick. Two causes: nothing was warmed up before "ready", and the
microphone queue (32 s) let the wake word check fall far behind, then threw away the NEWEST
audio when full. These tests keep both fixed."""
import queue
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
