"""Voice parts that don't need a microphone or the voice models."""
import numpy as np

from agent.voice.audio import FRAME, level, meter
from agent.voice.listen import record_utterance
from agent.voice.stt import hint_text
from agent.voice.tts import voice_files, voice_urls


def frames(*parts):
    """parts: (seconds, loudness) -> 80 ms int16 frames of noise at that loudness."""
    rng = np.random.default_rng(0)
    out = []
    for seconds, loudness in parts:
        for _ in range(int(seconds / 0.08)):
            out.append((rng.standard_normal(FRAME) * loudness).astype(np.int16))
    return out


def test_records_from_speech_start_to_silence():
    audio = record_utterance(iter(frames((1.0, 50), (1.5, 3000), (2.0, 50), (2.0, 3000))))
    assert audio is not None
    seconds = len(audio) / 16000
    assert 2.2 < seconds < 3.0     # 1.5 s speech + ~0.9 s silence + a little before; not the 2nd phrase


def test_nobody_speaks():
    assert record_utterance(iter(frames((7.0, 50)))) is None


def test_a_click_is_not_speech():
    assert record_utterance(iter(frames((1.0, 50), (0.08, 5000), (3.0, 50)))) is None


def test_long_speech_is_cut_at_the_limit():
    audio = record_utterance(iter(frames((0.5, 50), (20.0, 3000))), max_seconds=5)
    assert abs(len(audio) / 16000 - 5) < 0.2


def test_noisy_room_raises_the_bar():
    # a fan at 800 is "the room"; speech at 4000 still counts, the fan alone doesn't
    assert record_utterance(iter(frames((7.0, 800)))) is None
    assert record_utterance(iter(frames((2.0, 800), (1.0, 4000), (1.5, 800)))) is not None


def test_level_and_meter():
    assert level(np.zeros(FRAME, np.int16)) == 0.0
    assert meter(1500, full=3000, width=10) == "█████·····"


def test_voice_links_and_hints(tmp_path):
    assert voice_urls("en_US-lessac-medium") == (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json")
    assert voice_files("en_US-lessac-medium", tmp_path)[0] == tmp_path / "en_US-lessac-medium.onnx"
    assert hint_text([]) is None
    assert hint_text(["loadkom", "Endless Space 2"]).endswith("Names: loadkom, Endless Space 2.")


def test_known_names(settings):
    from agent.voice.__main__ import known_names
    settings["modes"]["Work"] = {"steps": [{"project": "P:/x/ui-console", "title": "ui-console"}]}
    names = known_names(settings)
    assert "spotify" in names and "valorant" in names and "Work" in names and "ui-console" in names


def test_robot_effects():
    from agent.voice.tts import robotize
    rate = 22050
    t = np.arange(rate) / rate
    voice = (np.sin(2 * np.pi * 180 * t) * 12000).astype(np.int16)        # one second of a "voice"
    assert np.array_equal(robotize(voice, rate, "none"), voice)
    robot = robotize(voice, rate, "robot")
    deep = robotize(voice, rate, "deep robot")
    assert robot.dtype == np.int16 and len(robot) == len(voice) and not np.array_equal(robot, voice)
    assert np.abs(robot).max() <= 32767 * 0.9 + 1                         # no clipping
    assert len(deep) > len(voice) * 1.15                                  # slower = lower pitch
    assert robotize(np.zeros(0, np.int16), rate, "robot").size == 0


def test_male_voice_links():
    from agent.voice.__main__ import MALE_VOICES
    assert voice_urls("en_US-hfc_male-medium")[0].endswith("/en/en_US/hfc_male/medium/en_US-hfc_male-medium.onnx")
    assert [name for name, _ in MALE_VOICES][0] == "en_US-ryan-medium"


def test_wake_peaks_and_recommendation():
    from agent.voice.wake import peaks, recommend_threshold
    stream = [0.0, 0.2, 0.7, 0.3, 0.0, 0.0, 0.15, 0.43, 0.02, 0.0, 0.38, 0.1, 0.01, 0.55, 0.0, 0.47, 0.06, 0.0]
    assert peaks(stream) == [0.7, 0.43, 0.38, 0.55, 0.47]
    assert peaks([0.0, 0.12, 0.0, 0.15, 0.01, 0.12]) == []               # background blips aren't attempts
    # the user's runs: attempts around 0.4-0.7, normal talk at 0.12 -> a threshold that catches most
    best = recommend_threshold([0.7, 0.43, 0.38, 0.55, 0.47], talk_max=0.12)
    assert 0.3 <= best <= 0.4 and sum(p >= best for p in [0.7, 0.43, 0.38, 0.55, 0.47]) >= 4
    assert best >= 0.12 + 0.1                                            # margin above normal talk
    assert recommend_threshold([0.4, 0.42], talk_max=0.38) is None         # too close to tell apart
    assert recommend_threshold([], talk_max=0.0) is None


def test_recommendation_prints_cleanly_with_float32_scores():
    from agent.voice.wake import recommend_threshold
    scores = [np.float32(x) for x in (0.24, 0.97, 0.93, 0.81, 0.82, 0.80, 0.91, 0.38, 0.49)]  # the real run
    best = recommend_threshold(scores, np.float32(0.02))
    assert type(best) is float and str(best) == "0.33"


def test_owner_voice_is_the_default_and_stays():
    """The owner chose HFC with no effect. Nothing may change it back to a robot voice."""
    import yaml
    from agent.settings import ROOT
    from agent.voice.__main__ import voice_settings
    shared = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["voice"]
    assert shared["voice"] == "en_US-hfc_male-medium" and shared["voice_effect"] == "none"
    v = voice_settings({})                      # no config at all
    assert v["voice"] == "en_US-hfc_male-medium" and v["effect"] == "none"


def test_made_up_phrases_from_silence_are_dropped():
    from agent.voice.stt import clean_transcript
    for junk in ("Thanks for watching!", " Thank you.", "you", "[Music]", "(silence)", "Please subscribe."):
        assert clean_transcript(junk) == "", junk
    assert clean_transcript("Thank you for opening Brave") == "Thank you for opening Brave"
    assert clean_transcript("open android folder") == "open android folder"
    for number in ("7.", "12", " 3!"):                       # a spoken list choice, seen in a real log
        assert clean_transcript(number) == number


def test_recorder_uses_a_known_background_level():
    """The beep's echo right after the wake word mustn't be taken as the room's level."""
    from agent.voice.listen import record_utterance
    echo, speech, quiet = (np.full(1280, v, np.int16) for v in (4000, 3000, 250))
    frames = [echo] * 3 + [speech] * 10 + [quiet] * 15
    assert record_utterance(iter(frames)) is None                         # learns 4000 as "quiet": misses you
    audio = record_utterance(iter(frames), noise_floor=280)
    assert audio is not None and len(audio) >= 10 * 1280


def test_wake_phrase_from_a_built_in_name_or_your_own_model():
    from agent.voice.wake import is_model_file, phrase_for
    assert phrase_for("hey_jarvis") == "Hey Jarvis"
    assert phrase_for("models/wake/hey_jarvis.onnx") == "Hey Jarvis"
    assert phrase_for(r"P:\models\Hey-Jarvis_v0.1.tflite") == "Hey Jarvis"
    assert is_model_file("x/hey_jarvis.onnx") and not is_model_file("hey_jarvis")
    from agent.voice.__main__ import voice_settings
    assert voice_settings({"voice": {"wake_word": "models/wake/hey_jarvis.onnx"}})["wake_phrase"] == "Hey Jarvis"
    assert voice_settings({"voice": {"wake_phrase": "Jarvis"}})["wake_phrase"] == "Jarvis"


def test_voice_download_skips_whats_already_here(monkeypatch, capsys, tmp_path):
    """23 Dec: installing again downloaded the wake word and speech model again."""
    from agent.voice import __main__ as voice_main
    monkeypatch.setattr(voice_main, "get_voice", lambda name, folder: True)
    monkeypatch.setattr(voice_main, "wake_files_present", lambda name: True)
    monkeypatch.setattr(voice_main, "stt_present", lambda model: True)
    assert voice_main.download({"voice": {}}, quiet=True) is True
    out = capsys.readouterr().out
    assert out.count("(already here)") == 2 and "↓" not in out and "Next:" not in out


def test_voice_download_reports_a_failure(monkeypatch, capsys):
    from agent.voice import __main__ as voice_main
    monkeypatch.setattr(voice_main, "get_voice", lambda name, folder: False)
    monkeypatch.setattr(voice_main, "wake_files_present", lambda name: True)
    monkeypatch.setattr(voice_main, "stt_present", lambda model: True)
    assert voice_main.download({"voice": {}}) is False
    assert "missing" in capsys.readouterr().out
