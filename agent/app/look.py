"""Colours, timings and where things go on screen. Plain Python, so it can be tested
without a window; ui.py draws with these."""
import math

ICON = 96            # the floating widget (the face is ~64 px; the rest is room for the ring)
FACE = 30            # face radius
GAP = 8              # between the icon and a bubble or the chat window
CHAT_W, CHAT_H = 360, 500
BUBBLE_MAX_W = 280

STATE_COLOURS = {            # the ring around the face
    "starting": "#9aa0a6",
    "waiting": "#f2a33a",
    "listening": "#34c46a",
    "hearing": "#ff7a45",
    "thinking": "#4c8dff",
    "speaking": "#8f6bff",
    "asleep": "#7a7f87",
    "text-only": "#5aa9c9",
    "error": "#e0524d",
}
STATE_WORDS = {
    "starting": "starting…",
    "waiting": "waiting for Ollama",
    "listening": "listening for \"{wake}\"",
    "hearing": "go ahead, I'm listening to you",
    "thinking": "thinking",
    "speaking": "speaking",
    "asleep": "asleep, microphone off",
    "text-only": "type to me (voice is off)",
    "error": "stopped by an error, see the log",
}


def state_words(state, wake="Hey Jarvis"):
    return STATE_WORDS.get(state, state).replace("{wake}", wake)


def bubble_seconds(text):
    """How long a speech bubble stays: long enough to read it."""
    return min(15.0, 3.5 + 0.06 * len(text or ""))


def clamp_to_screen(x, y, screen, size=ICON):
    """Keep the icon fully on a screen (screen = (left, top, width, height))."""
    left, top, width, height = screen
    return (min(max(x, left), left + width - size), min(max(y, top), top + height - size))


def default_icon_position(screen, size=ICON):
    """Bottom right, above the taskbar."""
    left, top, width, height = screen
    return left + width - size - 24, top + height - size - 24


def place_bubbles(icon_x, icon_y, bubble_w, bubble_h, screen, size=ICON):
    """Above the icon, centred on it; below it if there's no room above. Kept on screen."""
    left, top, width, height = screen
    x = icon_x + size // 2 - bubble_w // 2
    y = icon_y - bubble_h + 4                 # the bubble window's own bottom margin keeps a gap
    if y < top:
        y = icon_y + size - 4
    x = min(max(x, left + 4), left + width - bubble_w - 4)
    return x, y


def place_chat(icon_x, icon_y, screen, size=ICON, w=CHAT_W, h=CHAT_H):
    """Beside the icon, on whichever side has room; bottom-aligned with it."""
    left, top, width, height = screen
    x = icon_x - w - GAP if icon_x - w - GAP >= left else icon_x + size + GAP
    x = min(max(x, left + 4), left + width - w - 4)
    y = icon_y + size - h
    y = min(max(y, top + 4), top + height - h - 4)
    return x, y


# ---------------------------------------------------------------- animation curves (t in seconds)

def breathe(t, period=3.2):
    """0..1, a slow in-and-out (listening)."""
    return 0.5 - 0.5 * math.cos(2 * math.pi * t / period)


def squish(t, length=0.55):
    """(scale_x, scale_y) after a click: a squash, then a springy wobble back to 1."""
    if t < 0 or t >= length:
        return 1.0, 1.0
    wobble = math.exp(-7 * t) * math.sin(22 * t)
    return 1 + 0.16 * wobble, 1 - 0.16 * wobble


def ripple(t, length=0.7, start=FACE, end=ICON // 2):
    """(radius, opacity 0..1) of the ring that spreads out from a click, or None when done."""
    if t < 0 or t >= length:
        return None
    k = t / length
    eased = 1 - (1 - k) ** 3
    return start + (end - start) * eased, 1 - k


def blink(t, every=4.0, length=0.14):
    """How open the eyes are, 0..1: a quick blink every few seconds."""
    phase = t % every
    if phase > length:
        return 1.0
    return abs(1 - 2 * phase / length)
