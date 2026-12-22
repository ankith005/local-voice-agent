"""Colours, timings and where things go on screen. Plain Python, so it can be tested
without a window; ui.py draws with these."""
import math

ICON = 96            # the floating widget (the face is ~64 px; the rest is room for the ring)
FACE = 30            # face radius
GAP = 8              # between the icon and a bubble or the chat window
CHAT_W, CHAT_H = 360, 500
BUBBLE_MAX_W = 300
BUBBLE_FONT = 11

# Speech bubbles: solid and high-contrast, so they read over any wallpaper (light, dark or busy).
# kind -> (background, text, border)
BUBBLE_COLOURS = {
    "mine": ("#2f6fe4", "#ffffff", "#5b8fff"),        # what you said
    "reply": ("#101826", "#f3f6fa", "#2b5a80"),       # what Jarvis says
    "thinking": ("#101826", "#a9bdd3", "#3a3f8f"),    # while he works it out
}


def bubble_css(kind):
    background, text, border = BUBBLE_COLOURS.get(kind, BUBBLE_COLOURS["reply"])
    italic = " font-style: italic;" if kind == "thinking" else ""
    return ("QLabel { background: %s; color: %s; border: 1px solid %s; border-radius: 14px; "
            "padding: 9px 13px;%s }" % (background, text, border, italic))


def thinking_text(tick):
    """"Thinking", then one, two, three dots, over and over (tick counts up every ~0.4 s)."""
    return "Thinking" + "." * (tick % 4)


def contrast_ratio(foreground, background):
    """WCAG contrast between two #rrggbb colours (4.5 or more reads well)."""
    def luminance(colour):
        r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    a, b = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (a + 0.05) / (b + 0.05)

STATE_COLOURS = {            # the orb's colour in each state
    "starting": "#7f9cb8",
    "waiting": "#f2a33a",
    "listening": "#2fd3ff",     # Jarvis blue
    "hearing": "#ff8a3d",       # go ahead, I'm recording you
    "thinking": "#8a7dff",
    "speaking": "#5ff0ff",
    "asleep": "#6b7480",
    "text-only": "#4fb3c8",
    "error": "#ff4d4d",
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


# ---------------------------------------------------------------- the orb, as shapes

def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def orb_frame(state, t, hover=False, size=ICON):
    """One frame of the orb as plain shapes, drawn by Qt in the app and by Pillow for the
    icon and previews:
      {"glow": (radius, rgb, alpha), "core": (radius, rgb, brightness 0..1),
       "arcs": [(radius, width, start_deg, span_deg, rgb, alpha)], "dots": [(x, y, r, rgb, alpha)]}
    Coordinates are relative to the centre; angles in degrees, counter-clockwise."""
    rgb = _rgb(STATE_COLOURS.get(state, STATE_COLOURS["starting"]))
    asleep = state == "asleep"
    speed = {"thinking": 3.2, "hearing": 1.6, "speaking": 1.3, "asleep": 0.15, "waiting": 0.8,
             "starting": 0.8, "error": 0.3}.get(state, 0.55)
    if hover and not asleep:
        speed *= 2.2
    pulse = breathe(t, period={"speaking": 0.42, "hearing": 0.5, "thinking": 0.9}.get(state, 3.0))
    grow = 2.0 if hover else 0.0
    spin = t * 60 * speed

    glow_alpha = (0.10 if asleep else 0.22 + 0.18 * pulse) + (0.12 if hover else 0.0)
    core_r = 13 + (3.5 * pulse if state in {"speaking", "hearing"} else 1.2 * pulse) + (1 if hover else 0)
    arcs = []
    a = 0.35 if asleep else 0.95
    # outer ring: three long segments turning slowly
    for k in range(3):
        arcs.append((36 + grow, 2.6, spin + k * 120, 78, rgb, a))
    # middle ring: six short ticks turning the other way
    for k in range(6):
        arcs.append((29 + grow * 0.6, 3.4, -spin * 1.6 + k * 60, 22, rgb, a * 0.8))
    # thin full circle that brightens with the pulse
    arcs.append((40 + grow, 1.0, 0, 360, rgb, (0.15 if asleep else 0.25 + 0.35 * pulse)))
    # inner ring around the core, and a bright rim right on it (the "energy" edge)
    arcs.append((21 + grow * 0.3, 1.6, spin * 0.7, 300, rgb, a * 0.6))
    arcs.append((core_r + 2.2, 1.4, 0, 360, (255, 255, 255), 0.18 if asleep else 0.35 + 0.3 * pulse))
    if state == "thinking":                       # a bright comet chasing round
        arcs.append((33 + grow, 3.0, -t * 360 * 1.4, 40, (255, 255, 255), 0.85))
    dots = []
    if not asleep:                                # small lights orbiting the outer ring
        for k in range(3):
            ang = math.radians(spin * 0.8 + k * 120 + 60)
            dots.append((math.cos(ang) * (36 + grow), -math.sin(ang) * (36 + grow), 1.9, rgb, 0.9))
    return {"glow": (44 + grow + 2 * pulse, rgb, glow_alpha),
            "core": (core_r, rgb, 0.25 if asleep else 0.75 + 0.25 * pulse),
            "arcs": arcs, "dots": dots}


def frame_interval(state, hover=False, animating=False):
    """Milliseconds between frames: smooth only while something moves fast, gentle otherwise
    (every frame of a see-through window costs Windows some graphics work)."""
    if animating or hover or state in {"thinking", "speaking", "hearing"}:
        return 16        # ~60 fps
    if state in {"asleep", "error", "text-only"}:
        return 100       # 10 fps
    return 40            # 25 fps: the slow breathing and turning still look smooth
