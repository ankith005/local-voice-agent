"""Is this PC online, and if not, why: in words Jarvis can say.

Before going online (a web search, the weather, a YouTube video) Jarvis checks quickly. If the
Wi-Fi is off, or on but not connected, he says so straight away instead of trying several
sites and opening a browser page that can't load. He never turns the Wi-Fi on himself: that's
your call (and the guardrails block commands that switch network adapters on or off).
"""
import json
import socket
import subprocess
import sys

PROBES = (("1.1.1.1", 443), ("8.8.8.8", 443), ("208.67.222.222", 443))


def internet_ok(timeout=1.5):
    """True if any of a few well-known servers answers: quick when online."""
    for host, port in PROBES:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def _quiet(command, timeout=8):
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, creationflags=flags)
    return result.stdout


def adapters():
    """The PC's real network adapters: [{"name", "status", "wifi"}]. Windows only ([] elsewhere).
    Status is Windows' own word: Up, Disconnected, Disabled, Not Present (not translated)."""
    if sys.platform != "win32":
        return []
    out = _quiet(["powershell", "-NoProfile", "-Command",
                  ("Get-NetAdapter -Physical | Select-Object Name, InterfaceDescription, Status, "
                   "PhysicalMediaType | ConvertTo-Json -Compress")])
    if not out.strip():
        return []
    data = json.loads(out)
    found = []
    for a in data if isinstance(data, list) else [data]:
        kind = f"{a.get('PhysicalMediaType') or ''} {a.get('InterfaceDescription') or ''} {a.get('Name') or ''}".lower()
        found.append({"name": a.get("Name") or "", "status": str(a.get("Status") or ""),
                      "wifi": any(w in kind for w in ("802.11", "wi-fi", "wifi", "wireless", "wlan"))})
    return found


def wifi_radio_off():
    """True if the Wi-Fi radio is switched off (the Wi-Fi button, or airplane mode), False if on,
    None if Windows didn't say (no Wi-Fi, or a Windows language whose words we don't know)."""
    if sys.platform != "win32":
        return None
    out = _quiet(["netsh", "wlan", "show", "interfaces"]).lower()
    if "software off" in out or "hardware off" in out:
        return True
    if "software on" in out and "hardware on" in out:
        return False
    return None


def state():
    """{"online": True} when online; otherwise what's known about why."""
    if internet_ok():
        return {"online": True}
    try:
        found = adapters()
    except Exception:            # PowerShell slow or missing: say what we can
        found = []
    try:
        radio_off = wifi_radio_off()
    except Exception:
        radio_off = None
    up = [a["name"] for a in found if a["status"].lower() == "up"]
    wifi = [a for a in found if a["wifi"]]
    if up:
        wifi_state = "connected"
    elif radio_off:
        wifi_state = "off"
    elif wifi and all(a["status"].lower() == "disabled" for a in wifi):
        wifi_state = "disabled"
    elif wifi:
        wifi_state = "disconnected"
    else:
        wifi_state = None
    return {"online": False, "connected": up, "wifi": wifi_state, "known": bool(found) or radio_off is not None}


def explain(s, what):
    """What to say when `what` ("search the internet for cricket scores") can't be done, or None
    when it can be tried. Connected to a network: None, so it's tried (a proxy may still work)."""
    if not s or s.get("online") or s.get("connected"):
        return None
    turn_on = "Turn it on from the network icon at the bottom right of the taskbar, then ask me again."
    wifi = s.get("wifi")
    if wifi == "off":
        return f"Your Wi-Fi is turned off, so I can't {what}. {turn_on}"
    if wifi == "disabled":
        return (f"Your Wi-Fi adapter is turned off in Windows, so I can't {what}. Turn it on in Settings, "
                "Network & internet, Advanced network settings, then ask me again.")
    if wifi == "disconnected":
        return (f"Your Wi-Fi is on, but you're not connected to a network, so I can't {what}. "
                "Pick one from the network icon at the bottom right of the taskbar, then ask me again.")
    if s.get("known"):
        return f"This PC isn't connected to any network, no Wi-Fi and no cable, so I can't {what}."
    return f"I can't reach the internet right now, so I can't {what}. Check that your Wi-Fi or cable is connected."


def unreachable(s, what):
    """After trying: connected to a network, but nothing answered."""
    names = ", ".join(s.get("connected") or [])
    where = f"You're connected to {names}" if names else "You're connected to a network"
    return f"{where}, but the internet isn't reachable right now, so I couldn't {what}. Your router or connection may be down."
