"""The wake word, with openWakeWord. Runs on the CPU, frame by frame.

`name` is one of openWakeWord's built-in models ("hey_jarvis") or the path of your own
trained model file ("models/wake/hey_jarvis.onnx"), e.g. from openWakeWord's Colab notebook."""
import re


def peaks(scores, start=0.2, end=0.05):
    """Peak score of each attempt in a stream of scores: an attempt starts when the score
    rises above `start` and ends when it falls back under `end`. Small blips from background
    noise (under `start`) aren't attempts."""
    found, current = [], None
    for score in scores:
        if current is None:
            if score >= start:
                current = score
        elif score < end:
            found.append(current)
            current = None
        else:
            current = max(current, score)
    if current is not None:
        found.append(current)
    return found


def recommend_threshold(wake_peaks, talk_max, floor=0.2):
    """A threshold between normal talk and the wake phrase, or None if they overlap.

    Aims to catch most of your attempts (the second-weakest one, so a single mumble doesn't
    drag it down) while staying clearly above what normal talk reaches."""
    if not wake_peaks:
        return None
    # the model returns numpy float32 scores; plain floats print as 0.33, not 0.33000001311302185
    ordered = sorted(float(p) for p in wake_peaks)
    talk_max = float(talk_max)
    target = ordered[1] if len(ordered) >= 3 else ordered[0]
    low = max(talk_max + 0.1, floor)       # keep a margin above normal talk
    if target <= low:
        return None
    return float(round(max(low, min(target - 0.05, (target + low) / 2 + 0.05)), 2))


def is_model_file(name):
    return str(name).lower().endswith((".onnx", ".tflite"))


def phrase_for(name):
    """'hey_jarvis' or 'models/wake/hey_jarvis.onnx' -> 'Hey Jarvis' / 'Hey Jarvis' (what to say)."""
    stem = re.split(r"[\\/]", str(name))[-1]               # last part, with \ or / separators
    stem = re.sub(r"\.(onnx|tflite)$", "", stem, flags=re.I)
    stem = re.sub(r"_v\d+(\.\d+)*$", "", stem)            # hey_jarvis_v0.1 -> hey_jarvis
    return " ".join(w.capitalize() for w in re.split(r"[_\-\s]+", stem) if w)


class WakeWord:
    def __init__(self, name="hey_jarvis", threshold=0.5, vad=0.0):
        import openwakeword  # noqa: PLC0415
        from openwakeword.model import Model  # noqa: PLC0415
        if is_model_file(name):          # your own trained model: nothing to download
            from pathlib import Path  # noqa: PLC0415
            from agent.settings import ROOT  # noqa: PLC0415
            path = Path(name) if Path(name).is_absolute() else ROOT / name
            if not path.exists():
                raise FileNotFoundError(f"wake word model not found: {path}")
            name = str(path)
        else:
            try:  # first run only: fetch the small model files (a few MB)
                openwakeword.utils.download_models(model_names=[name])
            except Exception:  # already there, or offline: Model() says so if it's really missing
                pass
        self.name = name
        self.threshold = threshold
        self.vad = vad
        self.voice_check = None
        self.last_note = ""
        self._blocked_at = -100.0
        # The voice check (Silero VAD) runs here, not inside openWakeWord: its reset() never clears
        # the check's memory, which could stay stuck on "nobody is speaking" after a long loud
        # sound, and every "Hey Jarvis" then scored 0 (24 Dec: deaf for over a minute).
        if vad:
            try:
                from openwakeword.vad import VAD  # noqa: PLC0415
                self.voice_check = VAD()
            except Exception:  # older openWakeWord or VAD model missing: carry on without it
                self.vad = 0.0
        self.model = Model(wakeword_models=[name], inference_framework="onnx")

    def score(self, frame, now=None):
        """0 to 1: how sure it is that this frame ends the wake word."""
        import time  # noqa: PLC0415
        scores = self.model.predict(frame)
        raw = float(max(scores.values())) if scores else 0.0
        self.last_note = ""
        if self.voice_check is not None:
            self.voice_check(frame)
            recent = list(self.voice_check.prediction_buffer)[-7:-4]    # 0.3-0.5 s ago, as openWakeWord does
            speech = max(recent) if recent else 0.0
            if speech < self.vad:
                if raw >= self.threshold:
                    # the wake word is clear but the voice check says nobody spoke: twice in 10 s
                    # means the check is wrong, so clear its memory and believe the wake word
                    now = time.monotonic() if now is None else now
                    if now - self._blocked_at < 10:
                        self.last_note = f"voice check blocked the wake word twice (score {raw:.2f}); reset it"
                        self._reset_voice_check()
                        self._blocked_at = -100.0
                    else:
                        self.last_note = f"voice check blocked the wake word (score {raw:.2f}, speech {speech:.2f})"
                        self._blocked_at = now
                        raw = 0.0
                else:
                    raw = 0.0
        self.last_score = raw
        return raw

    def heard(self, frame):
        return self.score(frame) >= self.threshold

    def _reset_voice_check(self):
        if self.voice_check is not None:
            self.voice_check.reset_states()
            self.voice_check.prediction_buffer.clear()

    def warm_up(self, seconds=2.0):
        """Score a moment of silence: the first scores are slow (the models start up) and the
        detector needs a second or two of audio before it can hear the wake word at all."""
        import numpy as np  # noqa: PLC0415
        silence = np.zeros(1280, dtype=np.int16)
        for _ in range(int(seconds / 0.08)):
            self.model.predict(silence)
        self.reset()

    def reset(self):
        """Forget recent audio, e.g. after it fired, so it doesn't fire twice. The voice check too."""
        self.model.reset()
        self._reset_voice_check()
