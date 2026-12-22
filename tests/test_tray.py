"""The background (tray) version, with fakes: no tray, microphone or models needed."""
import threading
from pathlib import Path

import numpy as np
import pytest

from agent import startup, tray
from agent.voice import loop


# ---------------------------------------------------------------- sleep / goodbye in the loop

class Mic:
    def frames(self):
        while True:
            yield np.zeros(1280, np.int16)
    def clear(self):
        pass
    def __enter__(self):
        Mic.opened += 1
        return self
    def __exit__(self, *_):
        Mic.closed += 1


class Wake:
    name = "hey_jarvis"
    def reset(self):
        pass
    def heard(self, frame):
        return True


class STT:
    def __init__(self, texts):
        self.texts = list(texts)
    def transcribe(self, audio):
        return self.texts.pop(0)


class Speaker:
    def __init__(self):
        self.said = []
    def say(self, text):
        self.said.append(text)


class Tools:
    timers = []
    def use(self, *callbacks):
        pass


class Agent:
    def __init__(self):
        self.heard = []
    def handle(self, text):
        self.heard.append(text)
        return type("Reply", (), {"text": "Done.", "actions": [], "route": "fast"})()


@pytest.fixture(autouse=True)
def fake_recording(monkeypatch):
    monkeypatch.setattr("agent.voice.listen.record_utterance", lambda frames, **kw: np.ones(800, np.int16))
    Mic.opened = Mic.closed = 0


def run_loop(texts, control=None):
    speaker, states = Speaker(), []
    control = control or loop.Control(on_state=states.append)
    reason = loop.run(Agent(), Tools(), {}, speaker, Mic(), Wake(), STT(texts), log=lambda line: None, control=control)
    return reason, speaker.said, states


def test_go_to_sleep_ends_the_loop_with_sleep():
    reason, said, states = run_loop(["open brave", "go to sleep"])
    assert reason == "sleep" and said[-1].startswith("Going to sleep")
    assert states[:4] == ["speaking", "listening", "thinking", "speaking"]


def test_goodbye_and_stop_from_the_tray():
    assert run_loop(["goodbye"])[0] == "goodbye"
    control = loop.Control()
    control.stopping.set()
    assert run_loop([], control)[0] == "stopped"


def test_sleep_words():
    for words in ("go to sleep", "Sleep.", "stop listening", "pause", "take a break"):
        assert loop.SLEEP.match(words), words
    assert not loop.SLEEP.match("open sleep tracker")
    assert not loop.GOODBYE.match("go to sleep")


# ---------------------------------------------------------------- the tray app's worker

def test_worker_waits_for_ollama_then_sleeps_and_quits(tmp_path):
    attempts = []
    def make_parts(settings, log):
        attempts.append(1)
        if len(attempts) < 3:
            raise ConnectionError("not running")
        return {"agent": Agent(), "tools": Tools(), "speaker": Speaker(), "stt": STT(["go to sleep"]),
                "wake": Wake(), "microphone": Mic}
    app = tray.TrayApp({}, tray.Log(tmp_path / "jarvis.log"), make_parts=make_parts, retry_seconds=0)
    worker = threading.Thread(target=app.work, daemon=True)
    worker.start()
    for _ in range(200):                       # wait until it has fallen asleep
        if app.state == "asleep":
            break
        threading.Event().wait(0.01)
    assert app.state == "asleep" and len(attempts) == 3
    assert Mic.opened == Mic.closed == 1       # the microphone is closed while asleep
    app.quit()
    worker.join(2)
    assert not worker.is_alive()
    log = (tmp_path / "jarvis.log").read_text(encoding="utf-8")
    assert "Waiting for Ollama" in log and "asleep" in log


def test_worker_error_is_logged_not_raised(tmp_path):
    def broken(settings, log):
        raise FileNotFoundError("Voice files missing")
    app = tray.TrayApp({}, tray.Log(tmp_path / "jarvis.log"), make_parts=broken)
    app.work()
    assert app.state == "error"
    assert "Voice files missing" in (tmp_path / "jarvis.log").read_text(encoding="utf-8")


def test_icon_for_every_state():
    pytest.importorskip("PIL")
    for state in tray.STATES:
        image = tray.icon_image(state)
        assert image.size == (64, 64) and image.getpixel((32, 32))[3] == 255     # a solid orb in the middle


def test_only_one_copy_runs():
    first = tray.single_instance(port=47999)
    assert first is not None
    assert tray.single_instance(port=47999) is None
    first.close()


# ---------------------------------------------------------------- start at sign-in

def test_startup_shortcut_script_quotes_paths():
    script = startup.install_script(Path("C:/Users/O'Neil/Startup/x.lnk"), Path("P:/a b/pythonw.exe"), Path("P:/a b"))
    assert "CreateShortcut('C:" in script and "O''Neil" in script
    assert "$s.Arguments = '-m agent.app'" in script and script.endswith("$s.Save()")
    assert "IconLocation" not in script
    icon = Path("P:/a b/jarvis.ico")      # written with \ on Windows, / elsewhere
    assert f"$s.IconLocation = '{icon},0'" in startup.install_script(Path("x.lnk"), Path("y.exe"), Path("z"), icon=icon)


def test_install_and_remove(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    root = tmp_path / "repo"
    assert startup.install(root)[0] is False                       # no .venv yet: says so
    (root / ".venv" / "Scripts").mkdir(parents=True)
    (root / ".venv" / "Scripts" / "pythonw.exe").write_text("", encoding="utf-8")
    calls = []
    (startup.startup_folder() / "Local Voice Agent.lnk").parent.mkdir(parents=True, exist_ok=True)
    (startup.startup_folder() / "Local Voice Agent.lnk").write_text("", encoding="utf-8")   # the old tray one
    def fake_run(cmd, **kw):
        calls.append(cmd)
        startup.shortcut_path().write_text("", encoding="utf-8")   # what PowerShell would do
        return type("R", (), {"returncode": 0, "stderr": ""})()
    ok, message = startup.install(root, run=fake_run)
    assert ok and calls[0][0] == "powershell" and "Startup" in message
    assert not (startup.startup_folder() / "Local Voice Agent.lnk").exists()   # replaced, not doubled
    assert startup.remove() == (True, "Removed. It won't start at sign-in any more.")
    assert startup.remove()[0] is False
