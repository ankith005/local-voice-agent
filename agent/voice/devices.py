"""Which microphones Windows has right now, and which is the default: read from Windows' own list
in the registry (HKLM, read only). Cheap enough to check every couple of seconds, and it doesn't
touch the sound library, which only lists devices when it starts (24 Dec: a Bluetooth headset
connected while Jarvis ran wasn't seen)."""
import struct
import sys

CAPTURE = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture"
FRIENDLY = "{a45c254e-df1c-4efd-8020-67d146a850e0},14"       # "Headset (Noise Airwave Max 5)": what Windows shows
DESCRIPTION = "{a45c254e-df1c-4efd-8020-67d146a850e0},2"     # "Microphone", "Headset"
DEVICE_NAME = "{026e516e-b814-414b-83cd-856d6fef4822},2"     # the device's own name: "Noise Airwave Max 5", "Realtek(R) Audio"
INTERFACE = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"       # can be the adapter: "Intel® Smart Sound Technology for Bluetooth® Audio"
ACTIVE = 1
BLUETOOTH = set()        # names of the microphones that are Bluetooth, as last read (see is_bluetooth)
BLUETOOTH_WORDS = ("bluetooth", "hands-free", "handsfree", "airpods", "buds", "bth")


NEVER = (0, 0, 0, 0, 0, 0, 0)    # never made the default


def _when(value):
    """A 'Role:0' value (when it was made the default, as a SYSTEMTIME) as something sortable."""
    try:
        y, mo, _dow, d, h, mi, s, ms = struct.unpack("<8H", bytes(value)[:16])
        return (y, mo, d, h, mi, s, ms)
    except Exception:
        return NEVER


def _value(winreg, key, name):
    try:
        return str(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return ""


def _name(winreg, props):
    """ "Headset (Noise Airwave Max 5)", the way Windows builds it: the kind of device and the
    device's own name. The adapter's name is only a last resort."""
    friendly = _value(winreg, props, FRIENDLY)
    if friendly:
        return friendly
    description = _value(winreg, props, DESCRIPTION) or "Microphone"
    own = _value(winreg, props, DEVICE_NAME) or _value(winreg, props, INTERFACE)
    if not own and not _value(winreg, props, DESCRIPTION):
        raise OSError("no name")
    return f"{description} ({own})" if own else description


ADAPTER_WORDS = ("smart sound", "bluetooth", "intel", "audio device", "high definition audio")


def spoken_name(name):
    """What to call it aloud: "your Noise Airwave Max 5", or "your headset" when all Windows gives is
    the Bluetooth adapter's name."""
    short = short_name(name)
    if any(w in short.lower() for w in ADAPTER_WORDS):
        kind = str(name).split("(")[0].strip().lower() or "headset"
        return "headset" if kind in ("microphone", "") else kind
    return short


def short_name(name):
    """ "Headset (Noise Airwave Max 5)" -> "Noise Airwave Max 5", for saying it aloud."""
    import re  # noqa: PLC0415
    m = re.fullmatch(r"\s*(?:headset|headphones?|microphone|mic|hands-free|earbuds?)\s*\((.+)\)\s*", str(name), re.I)
    return m.group(1).strip() if m else str(name)


def microphones(winreg=None):
    """(default name, [names]) of the microphones connected now, as Windows shows them
    ("Headset (boAt Rockerz 450 Hands-Free AG Audio)"); (None, None) if Windows didn't say."""
    if winreg is None:
        if sys.platform != "win32":
            return None, None
        import winreg  # noqa: PLC0415
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CAPTURE)
    except OSError:
        return None, None
    names, default, newest = [], "", NEVER
    bluetooth = set()
    i = 0
    while True:
        try:
            guid = winreg.EnumKey(root, i)
        except OSError:
            break
        i += 1
        try:
            key = winreg.OpenKey(root, guid)
            if winreg.QueryValueEx(key, "DeviceState")[0] != ACTIVE:
                continue
            props = winreg.OpenKey(key, "Properties")
            name = _name(winreg, props)   # as Windows shows it (24 Dec: not the Bluetooth adapter's name)
            if any(w in " ".join(_value(winreg, props, k) for k in (INTERFACE, DEVICE_NAME, FRIENDLY)).lower()
                   for w in BLUETOOTH_WORDS):
                bluetooth.add(name)
        except OSError:
            continue
        names.append(name)
        try:
            when = _when(winreg.QueryValueEx(key, "Role:0")[0])
        except OSError:
            when = NEVER
        if when > newest:
            newest, default = when, name
    BLUETOOTH.clear()
    BLUETOOTH.update(bluetooth)
    return (default or (names[0] if names else "")), names


def is_bluetooth(name):
    """A Bluetooth microphone? (Windows' list says so, or the name does: "Hands-Free", "AirPods")."""
    return name in BLUETOOTH or any(w in str(name).lower() for w in BLUETOOTH_WORDS)
