"""Speech output with Piper: natural-sounding, fast on the CPU, fully offline."""
from pathlib import Path

import numpy as np

VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/{lang}/{locale}/{name}/{quality}/{voice}{ext}"


def voice_files(voice, folder):
    """('en_US-lessac-medium', folder) -> (model .onnx, config .onnx.json) paths."""
    folder = Path(folder)
    return folder / f"{voice}.onnx", folder / f"{voice}.onnx.json"


def voice_urls(voice):
    """Download links on Hugging Face for a voice like 'en_US-lessac-medium'."""
    locale, name, quality = voice.split("-")
    base = dict(lang=locale.split("_")[0], locale=locale, name=name, quality=quality, voice=voice)
    return VOICE_URL.format(ext=".onnx", **base), VOICE_URL.format(ext=".onnx.json", **base)


EFFECTS = ("none", "robot", "deep robot")


def robotize(samples, rate, style="robot"):
    """Make a voice sound like a robot, with a little maths on the sound wave:
    - ring: multiply by a low 50 Hz tone, which gives the classic metallic buzz
    - echo: add a copy 6 ms later, which makes it hollow and tinny
    - grain: fewer loudness steps, a slightly "digital" edge
    - "deep robot" also lowers the pitch by playing it a bit slower.
    Half the original voice is kept, so words stay easy to understand."""
    if style in (None, "", "none"):
        return np.asarray(samples, dtype=np.int16)
    x = np.asarray(samples, dtype=np.float32) / 32768.0
    t = np.arange(len(x)) / rate
    x = 0.55 * x + 0.65 * x * np.sin(2 * np.pi * 50 * t)
    delay = int(0.006 * rate)
    if 0 < delay < len(x):
        echoed = x.copy()
        echoed[delay:] += 0.6 * x[:-delay]
        x = echoed
    x = np.round(x * 48) / 48
    if style == "deep robot":
        x = np.interp(np.arange(0, len(x) - 1, 0.85), np.arange(len(x)), x)
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    return (x / peak * 0.9 * 32767).astype(np.int16) if peak else x.astype(np.int16)


class Speaker:
    def __init__(self, model_path, effect="none"):
        self.effect = effect
        try:
            from piper_tts import PiperVoice  # noqa: PLC0415 - name since piper-tts 1.9
        except ImportError:
            from piper import PiperVoice  # noqa: PLC0415 - older releases
        self.voice = PiperVoice.load(str(model_path))

    def audio(self, text):
        """(int16 samples, sample rate) for `text`."""
        chunks, rate = [], self.voice.config.sample_rate
        if hasattr(self.voice, "synthesize"):
            for chunk in self.voice.synthesize(text):
                rate = getattr(chunk, "sample_rate", rate)
                chunks.append(np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16))
        else:  # piper-tts before 1.3
            for raw in self.voice.synthesize_stream_raw(text):
                chunks.append(np.frombuffer(raw, dtype=np.int16))
        samples = np.concatenate(chunks) if chunks else np.zeros(0, np.int16)
        return robotize(samples, rate, self.effect), rate

    def warm_up(self):
        """Make (but don't play) a word: the first one is the slow one."""
        self.audio("Ready.")

    def say(self, text):
        from agent.voice.audio import play  # noqa: PLC0415
        samples, rate = self.audio(text)
        if samples.size:
            play(samples, rate)
