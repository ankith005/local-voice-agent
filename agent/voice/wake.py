"""The wake word ("Hey Jarvis"), with openWakeWord. Runs on the CPU, frame by frame."""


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


class WakeWord:
    def __init__(self, name="hey_jarvis", threshold=0.5, vad=0.0):
        import openwakeword  # noqa: PLC0415
        from openwakeword.model import Model  # noqa: PLC0415
        try:  # first run only: fetch the small model files (a few MB)
            openwakeword.utils.download_models(model_names=[name])
        except Exception:  # already there, or offline: Model() says so if it's really missing
            pass
        self.name = name
        self.threshold = threshold
        self.vad = vad
        if vad:  # only score audio that contains speech: fewer false triggers from noise
            try:
                self.model = Model(wakeword_models=[name], inference_framework="onnx", vad_threshold=vad)
                return
            except Exception:  # older openWakeWord or VAD model missing: carry on without it
                self.vad = 0.0
        self.model = Model(wakeword_models=[name], inference_framework="onnx")

    def score(self, frame):
        """0 to 1: how sure it is that this frame ends the wake word."""
        scores = self.model.predict(frame)
        self.last_score = float(max(scores.values())) if scores else 0.0
        return self.last_score

    def heard(self, frame):
        return self.score(frame) >= self.threshold

    def reset(self):
        """Forget recent audio, e.g. after it fired, so it doesn't fire twice."""
        self.model.reset()
