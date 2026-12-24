"""Which English you speak: standard, or Indian English. Whisper has no "Indian English" mode, but
the hint it's given before it listens steers how it spells what it hears: told the speaker has an
Indian accent and may say Hindi and Indian names, "Barsaat" stops coming out as "berserk" (24 Dec).

voice: accent: auto (the default) uses Windows' region: India -> Indian English. Saying "I speak
Indian English" (or "normal English") saves assistant: accent, which wins over the config file."""
import sys

CHOICES = ("auto", "standard", "indian")

INDIAN_HINT = ("The speaker has an Indian accent and may say Hindi words and Indian names, like Barsaat, "
               "Kesariya, Tum Hi Ho, Arijit Singh, Shreya Ghoshal, A. R. Rahman, Bollywood, Hyderabad, "
               "Bengaluru, Chennai, Mumbai, Delhi, Kolkata, Pune, lakh, crore, rupees, Diwali, IPL, Virat Kohli, "
               "Flipkart, Swiggy, Zomato, Paytm, Hotstar, JioCinema.")
INDIAN_WORDS = ["Barsaat", "Kesariya", "Tum Hi Ho", "Arijit Singh", "Shreya Ghoshal", "A. R. Rahman", "Bollywood",
                "Hyderabad", "Bengaluru", "lakh", "crore", "rupees", "Diwali", "IPL", "Flipkart", "Swiggy",
                "Zomato", "Paytm", "Hotstar", "JioCinema"]


def windows_region():
    """ "IN" for India (from Windows' region, or the language setting en-IN), or "" if unknown."""
    if sys.platform != "win32":
        return ""
    import ctypes  # noqa: PLC0415
    buf = ctypes.create_unicode_buffer(85)
    try:
        if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, 85) and buf.value:
            return buf.value.upper()
    except Exception:
        pass                   # older Windows 10 has no GetUserDefaultGeoName: try the locale below
    try:
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85) and "-" in buf.value:
            return buf.value.rsplit("-", 1)[1].upper()
    except Exception:
        pass                   # no locale either: the region is unknown, so standard English
    return ""


def setting(settings):
    """What's chosen: assistant: accent (said to Jarvis) wins over voice: accent (the config file)."""
    chosen = (settings.get("assistant") or {}).get("accent") or (settings.get("voice") or {}).get("accent") or "auto"
    chosen = str(chosen).strip().lower()
    return chosen if chosen in CHOICES else "auto"


def resolve(settings, region=None):
    """ "indian" or "standard"."""
    chosen = setting(settings)
    if chosen != "auto":
        return chosen
    region = windows_region() if region is None else region
    return "indian" if region == "IN" else "standard"


def spoken(choice):
    return "Indian English" if choice == "indian" else "standard English"
