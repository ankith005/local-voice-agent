"""Speech to text with faster-whisper, on the CPU (the GPU stays free for the LLM)."""
import numpy as np


def hint_text(names, limit=60):
    """A prompt that nudges Whisper towards your names ("loadkom", "Endless Space 2")."""
    names = [str(n) for n in names if n][:limit]
    if not names:
        return None
    return "Commands for a computer assistant, like open, launch, start, set up, folder. Names: " + \
        ", ".join(names) + "."


# What Whisper tends to "hear" in silence or noise (it was trained on lots of video subtitles)
HALLUCINATIONS = {
    "thanks for watching", "thank you for watching", "thank you", "thanks", "you", "bye", "okay",
    "please subscribe", "subscribe", "like and subscribe", "see you next time", "see you in the next video",
    "i'll see you next time", "thank you so much for watching", "music", "applause", "silence",
}


def clean_transcript(text):
    """'' if the text is only a typical made-up phrase, else the text."""
    import re  # noqa: PLC0415
    bare = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    bare = re.sub(r"\s+", " ", bare)
    if not bare or bare in HALLUCINATIONS or re.fullmatch(r"(?:\[.*\]|\(.*\))", text.strip()):
        return ""
    return text


class Transcriber:
    def __init__(self, model="small.en", hints=()):
        from faster_whisper import WhisperModel  # noqa: PLC0415
        # int8 on the CPU: fast enough for short commands, and uses no GPU memory
        self.model = WhisperModel(model, device="cpu", compute_type="int8")
        self.prompt = hint_text(hints)

    def transcribe(self, samples):
        audio = np.asarray(samples, dtype=np.float32) / 32768.0
        segments, _ = self.model.transcribe(audio, language="en", beam_size=1, initial_prompt=self.prompt,
                                            condition_on_previous_text=False, vad_filter=False)
        self.last_raw = " ".join(segment.text.strip() for segment in segments).strip()
        return clean_transcript(self.last_raw)
