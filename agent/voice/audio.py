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
        extra = None
        if isinstance(device, int):               # WASAPI only takes the device's own rate unless told to convert
            try:
                if "WASAPI" in sd.query_hostapis(sd.query_devices(device)["hostapi"])["name"]:
                    extra = sd.WasapiSettings(auto_convert=True)
            except Exception:
                extra = None
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                     device=device, callback=self._on_audio, extra_settings=extra)

    def _on_audio(self, indata, frames, time_info, status):
        frame = indata[:, 0].copy()
        try:
            self._queue.put_nowait(frame)
        except queue.Full:  # nobody is reading fast enough: drop the oldest audio, keep the newest
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass        # the reader took it meanwhile: there's room now
            try:
                self._queue.put_nowait(frame)
            except queue.Full:
                return      # still full (the reader is far behind): this frame is dropped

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

    def frames(self, timeout=None):
        """Each 80 ms frame as it comes. With a timeout, None when nothing came in that long (the
        microphone turned off in Windows sends nothing at all), so the reader isn't stuck."""
        while True:
            if timeout is None:
                yield self._queue.get()
                continue
            try:
                yield self._queue.get(timeout=timeout)
            except queue.Empty:
                yield None

    def clear(self):
        """Forget audio heard so far (e.g. the agent's own voice)."""
        while not self._queue.empty():
            self._queue.get_nowait()


def refresh_devices():
    """The sound library lists devices once, when it starts. A headset plugged in later is only
    seen after it starts again (only while no microphone is open)."""
    import sounddevice as sd  # noqa: PLC0415
    sd._terminate()
    sd._initialize()


def squash(name):
    """Letters and digits only, lower case: "Headset (Intel® Smart Sound Te" and the full Windows name
    compare equal up to where the shorter one stops (® and the like can come through garbled)."""
    text = str(name).lower()
    for mark in ("(r)", "(tm)", "\u00ae", "\u2122"):      # (R), (TM), the registered and trade mark signs
        text = text.replace(mark, "")
    return "".join(ch for ch in text if ch.isascii() and ch.isalnum())


# Windows lists each microphone once per sound system. MME takes any sample rate (16 kHz here);
# WASAPI needs converting (see Microphone).
HOST_ORDER = ("MME", "Windows DirectSound", "Windows WASAPI")


def name_matches(wanted, have):
    a, b = squash(wanted), squash(have)
    if len(a) < 6 or len(b) < 6:
        return a == b and bool(a)
    return a.startswith(b) or b.startswith(a)


def find_input(name):
    """The number of the microphone called `name` (Windows lists each one several times, once per
    sound system; names can be cut short to 31 letters), or None."""
    import sounddevice as sd  # noqa: PLC0415
    found = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] < 1 or not name_matches(name, d["name"]):
            continue
        host = sd.query_hostapis(d["hostapi"])["name"]
        rank = HOST_ORDER.index(host) if host in HOST_ORDER else len(HOST_ORDER)
        found.append((rank, i))
    return min(found)[1] if found else None


def newest_input(before):
    """A microphone that's in the sound library's list now but wasn't in `before` (input_names()
    from before it refreshed): the headset that just connected. The best sound system first."""
    import sounddevice as sd  # noqa: PLC0415
    if before is None:
        return None
    old = {entry.split(": ", 1)[1] for entry in before if ": " in entry}
    new = []
    for i, d in enumerate(sd.query_devices()):
        host = sd.query_hostapis(d["hostapi"])["name"]
        if d["max_input_channels"] > 0 and f"{d['name']} [{host}]" not in old:
            new.append((HOST_ORDER.index(host) if host in HOST_ORDER else len(HOST_ORDER), i))
    return min(new)[1] if new else None


def input_names():
    """Every microphone the sound library lists, with its sound system (for the log)."""
    import sounddevice as sd  # noqa: PLC0415
    return [f"{i}: {d['name']} [{sd.query_hostapis(d['hostapi'])['name']}]"
            for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]


def device_name(device=None):
    """The name of microphone number `device` (None: the default), as the sound library calls it."""
    import sounddevice as sd  # noqa: PLC0415
    return sd.query_devices(device, kind="input")["name"]


def whoosh_samples(rate=RATE):
    """A soft rising whoosh and a small chime: Jarvis jumping to your headset."""
    t = np.arange(int(rate * 0.55)) / rate
    sweep = np.sin(2 * np.pi * (300 * t + (1300 - 300) / (2 * 0.55) * t ** 2))      # 300 Hz up to 1.3 kHz
    rng = np.random.default_rng(7)
    air = np.convolve(rng.standard_normal(t.size), np.ones(24) / 24, mode="same")    # soft, breathy noise
    swell = np.sin(np.pi * t / t[-1]) ** 2                                         # in and out
    body = (0.35 * sweep + 0.9 * air) * swell
    c = np.arange(int(rate * 0.22)) / rate
    chime = (np.sin(2 * np.pi * 880 * c) + 0.6 * np.sin(2 * np.pi * 1320 * c)) * np.exp(-c * 14)
    out = np.concatenate([body, 0.55 * chime])
    return (out / np.max(np.abs(out)) * 9000).astype(np.int16)


def whoosh():
    play(whoosh_samples(), RATE)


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
