"""Speech to text with faster-whisper, on the CPU (the GPU stays free for the LLM)."""
import re

import numpy as np


def hint_text(names, limit=60, accent="standard"):
    """A prompt that nudges Whisper towards your names ("loadkom", "Endless Space 2"), and for Indian
    English, towards Hindi and Indian words. That part goes last: a long prompt loses its start."""
    names = [str(n) for n in names if n][:limit]
    if accent == "indian":
        from agent.voice.accent import INDIAN_HINT  # noqa: PLC0415
        lead = "Commands for a computer assistant, like open, play, search, folder."
        return f"{lead} Names: {', '.join(names[:40])}. {INDIAN_HINT}" if names else f"{lead} {INDIAN_HINT}"
    if not names:
        return None
    return "Commands for a computer assistant, like open, launch, start, set up, folder. Names: " + \
        ", ".join(names) + "."


# What Whisper tends to "hear" in silence or noise (it was trained on lots of video subtitles)
# (not real answers like "okay", "yes" or "bye": people do say those)
HALLUCINATIONS = {"thank you", "thanks", "you", "music", "applause", "silence", "subscribe"}
JUNK = re.compile(r"thank(?:s| you)(?: so much| very much)? for watching|see you (?:in the |at the )?next "
                  r"(?:time|video|one)|please subscribe|like and subscribe|subscribe to (?:my|the|our) channel|"
                  r"subtitles by|transcribed by|amara\.org", re.I)


def clean_transcript(text):
    """'' if the text is only a typical made-up phrase, else the text."""
    if JUNK.search(text):                 # "Thank you for watching, see you next time."
        return ""
    bare = re.sub(r"[^a-z0-9' ]", "", text.lower()).strip()      # keep digits: "7." is an answer
    bare = re.sub(r"\s+", " ", bare)
    if not bare or bare in HALLUCINATIONS or re.fullmatch(r"(?:\[.*\]|\(.*\))", text.strip()):
        return ""
    return text


class Transcriber:
    def __init__(self, model="small.en", hints=(), beam_size=3, accent="standard"):
        from faster_whisper import WhisperModel  # noqa: PLC0415
        # int8 on the CPU: fast enough for short commands, and uses no GPU memory
        self.model = WhisperModel(model, device="cpu", compute_type="int8")
        self.beam_size = max(1, int(beam_size))   # >1: weighs a few readings, fewer "Flows what, sir?" mix-ups
        self.hotwords_supported = True
        self.accent = accent
        self.set_hints(hints)

    def set_hints(self, names, accent=None):
        """Your app, game and folder names, so they're written right ("loadkom", "WhatsApp"); and with
        accent "indian", Hindi and Indian words too."""
        if accent is not None:
            self.accent = accent
        current = getattr(self, "accent", "standard")
        names = [str(n) for n in names if n]
        self.prompt = hint_text(names, limit=80, accent=current)
        if current == "indian":
            from agent.voice.accent import INDIAN_WORDS  # noqa: PLC0415
            names = names + INDIAN_WORDS
        self.hotwords = ", ".join(dict.fromkeys(names))[:600] or None

    def warm_up(self):
        """The first transcription is the slow one: do it on a second of silence."""
        segments, _ = self.model.transcribe(np.zeros(16000, dtype=np.float32), language="en", beam_size=1,
                                            condition_on_previous_text=False, vad_filter=False)
        list(segments)                      # it's lazy: this runs it

    def transcribe(self, samples):
        audio = np.asarray(samples, dtype=np.float32) / 32768.0
        options = dict(language="en", beam_size=self.beam_size, initial_prompt=self.prompt,
                       condition_on_previous_text=False, vad_filter=False)
        if self.hotwords and self.hotwords_supported:
            options["hotwords"] = self.hotwords
        try:
            segments, _ = self.model.transcribe(audio, **options)
        except TypeError:                   # an older faster-whisper without hotwords
            self.hotwords_supported = False
            options.pop("hotwords", None)
            segments, _ = self.model.transcribe(audio, **options)
        self.last_raw = " ".join(segment.text.strip() for segment in segments).strip()
        return clean_transcript(self.last_raw)
