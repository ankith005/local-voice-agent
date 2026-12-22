"""Recording one thing the user says: from when they start talking until they stop.

A simple loudness-based detector: it learns how loud the room is, counts a frame as
speech when it's clearly louder, and stops after a short silence. Pure numpy, so it's
easy to test with made-up audio.
"""
from collections import deque

import numpy as np

from agent.voice.audio import FRAME_SECONDS, level


def record_utterance(frames, *, start_timeout=6.0, max_seconds=12.0, end_silence=0.9,
                     min_speech=0.15, sensitivity=3.0, calibration_frames=3, noise_floor=None):
    """Collect frames from the start of speech to the end. Returns int16 samples, or
    None if nobody spoke within `start_timeout` seconds (or it was only a click).

    The first few frames teach it the room's background level (a fan, traffic). It
    takes the quietest of them, so starting to talk straight away doesn't spoil it.
    If the caller already knows the background level (`noise_floor`, measured before the
    wake word), that is used instead: the frames right after a beep can hold its echo."""
    noise = max(noise_floor, 50.0) if noise_floor else None
    calibration = []
    before = deque(maxlen=4)  # a little audio from just before speech started
    collected, speaking = [], False
    waited = silent = speech = 0.0

    for frame in frames:
        loudness = level(frame)
        if noise is None:
            calibration.append(loudness)
            before.append(frame)
            waited += FRAME_SECONDS
            if len(calibration) >= calibration_frames:
                noise = max(min(calibration), 50.0)
            continue
        loud = loudness > max(noise * sensitivity, 300.0)
        if not speaking:
            waited += FRAME_SECONDS
            before.append(frame)
            if loud:
                speaking, collected = True, list(before)
                speech += FRAME_SECONDS
            elif waited >= start_timeout:
                return None
            else:
                noise = 0.9 * noise + 0.1 * loudness  # keep learning the room's background level
            continue
        collected.append(frame)
        if loud:
            silent = 0.0
            speech += FRAME_SECONDS
        else:
            silent += FRAME_SECONDS
        if silent >= end_silence or len(collected) * FRAME_SECONDS >= max_seconds:
            break

    if speech < min_speech or not collected:
        return None
    return np.concatenate(collected).astype(np.int16)
