"""Microphone in, speaker out, through sounddevice (PortAudio).

Audio is 16 kHz, mono, 16-bit: the format the wake word and speech models expect.
The microphone delivers 80 ms frames (1280 samples), openWakeWord's chunk size.
"""
import queue

import numpy as np

RATE = 16000
FRAME = 1280                    # samples per frame: 80 ms at 16 kHz
FRAME_SECONDS = FRAME / RATE


def level(frame):
    """Loudness of a frame (root mean square of the samples)."""
    samples = np.asarray(frame, dtype=np.float32)
    return float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0


def meter(value, full=3000, width=30):
    """A text bar for a level: '█████·········'."""
    filled = min(width, int(width * value / full))
    return "█" * filled + "·" * (width - filled)


class Microphone:
    """`with Microphone() as mic: for frame in mic.frames(): ...`"""

    def __init__(self, device=None):
        import sounddevice as sd  # noqa: PLC0415 - only needed when listening
        self._queue = queue.Queue(maxsize=400)
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                     device=device, callback=self._on_audio)

    def _on_audio(self, indata, frames, time_info, status):
        frame = indata[:, 0].copy()
        try:
            self._queue.put_nowait(frame)
        except queue.Full:  # nobody is reading fast enough: drop the oldest audio, keep the newest
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(frame)
            except queue.Full:
                pass

    def backlog(self):
        """How many frames are waiting to be read (each is 80 ms)."""
        return self._queue.qsize()

    def skip_to_latest(self, keep=4):
        """Drop old waiting audio, keeping the last `keep` frames. Returns how many were dropped."""
        dropped = 0
        while self._queue.qsize() > keep:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
            dropped += 1
        return dropped

    def __enter__(self):
        self.stream.start()
        return self

    def __exit__(self, *_):
        self.stream.stop()
        self.stream.close()

    def frames(self):
        while True:
            yield self._queue.get()

    def clear(self):
        """Forget audio heard so far (e.g. the agent's own voice)."""
        while not self._queue.empty():
            self._queue.get_nowait()


def play(samples, rate):
    """Play int16 samples and wait until done."""
    import sounddevice as sd  # noqa: PLC0415
    sd.play(np.asarray(samples, dtype=np.int16), rate)
    sd.wait()


def beep(frequency=880, seconds=0.12, rate=RATE):
    """A short tone: "I'm listening"."""
    t = np.arange(int(rate * seconds)) / rate
    fade = np.minimum(1, np.minimum(t, seconds - t) * 40)
    play((np.sin(2 * np.pi * frequency * t) * fade * 9000).astype(np.int16), rate)


def devices():
    import sounddevice as sd  # noqa: PLC0415
    return sd.query_devices()
