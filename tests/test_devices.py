"""Windows' own list of microphones (agent/voice/devices.py), with a fake registry."""
import struct

from agent.voice import devices


def when(*parts):                      # a SYSTEMTIME: year, month, weekday, day, hour, minute, second, ms
    return struct.pack("<8H", *parts)


class FakeRegistry:
    HKEY_LOCAL_MACHINE = "HKLM"

    def __init__(self, endpoints):
        self.endpoints = endpoints     # {guid: {"DeviceState": 1, "Role:0": ..., "props": {...}}}

    def OpenKey(self, parent, sub):
        if parent == "HKLM":
            return ("root", "")
        if parent == ("root", ""):
            return ("endpoint", sub)
        if parent[0] == "endpoint" and sub == "Properties":
            return ("props", parent[1])
        raise OSError(sub)

    def EnumKey(self, key, i):
        guids = list(self.endpoints)
        if i >= len(guids):
            raise OSError("no more")
        return guids[i]

    def QueryValueEx(self, key, name):
        values = self.endpoints[key[1]]
        values = values["props"] if key[0] == "props" else values
        if name not in values:
            raise OSError(name)
        return values[name], 1


LAPTOP = {"DeviceState": 1, "Role:0": when(2026, 12, 1, 1, 9, 0, 0, 0),
          "props": {devices.DESCRIPTION: "Microphone", devices.INTERFACE: "Realtek(R) Audio"}}
HEADSET = {"DeviceState": 1, "Role:0": when(2026, 12, 4, 24, 12, 55, 0, 0),
           "props": {devices.FRIENDLY: "Headset (Noise Airwave Max 5)", devices.DESCRIPTION: "Headset",
                     devices.INTERFACE: "Intel® Smart Sound Technology for Bluetooth® Audio"}}
UNPLUGGED = {"DeviceState": 8, "props": {devices.DESCRIPTION: "Old USB mic"}}


def test_the_list_and_the_default():
    reg = FakeRegistry({"{a}": LAPTOP, "{b}": HEADSET, "{c}": UNPLUGGED})
    default, names = devices.microphones(reg)
    assert names == ["Microphone (Realtek(R) Audio)", "Headset (Noise Airwave Max 5)"]      # the names Windows shows
    assert default == "Headset (Noise Airwave Max 5)"                       # made default most recently


def test_only_the_laptop():
    default, names = devices.microphones(FakeRegistry({"{a}": LAPTOP, "{c}": UNPLUGGED}))
    assert (default, names) == ("Microphone (Realtek(R) Audio)", ["Microphone (Realtek(R) Audio)"])


def test_unreadable_means_unknown():
    class Locked(FakeRegistry):
        def OpenKey(self, parent, sub):
            raise OSError("access denied")
    assert devices.microphones(Locked({})) == (None, None)


def test_the_app_checks_every_two_seconds():
    from pathlib import Path
    ui = (Path(__file__).parents[1] / "agent" / "app" / "ui.py").read_text(encoding="utf-8")
    assert "devices.microphones()" in ui and "self.mic_timer.start(2000)" in ui


def test_microphone_names_match_however_windows_spells_them():
    """24 Dec 13:13: the headset wasn't found and he stayed on the laptop mic."""
    from agent.voice.audio import name_matches
    full = "Headset (Intel® Smart Sound Technology for Bluetooth® Audio)"
    for short in ("Headset (Intel® Smart Sound Te", "Headset (IntelÂ® Smart Sound T", "Headset (Intel(R) Smart Sound T", full):
        assert name_matches(full, short), short
    assert not name_matches(full, "Microphone (Realtek(R) Audio)")
    assert not name_matches(full, "Head")                          # too short to mean anything


def test_his_question_says_the_headsets_own_name():
    assert devices.short_name("Headset (Noise Airwave Max 5)") == "Noise Airwave Max 5"
    assert devices.short_name("Microphone (Realtek(R) Audio)") == "Realtek(R) Audio"
    assert devices.short_name("AirPods Pro") == "AirPods Pro"


def test_the_name_windows_builds_when_there_is_no_friendly_name():
    """24 Dec 13:28: he asked about "your Intel® Smart Sound Technology for Bluetooth® Audio"."""
    sst = {"DeviceState": 1, "props": {devices.DESCRIPTION: "Headset", devices.DEVICE_NAME: "Noise Airwave Max 5",
                                       devices.INTERFACE: "Intel® Smart Sound Technology for Bluetooth® Audio"}}
    assert devices.microphones(FakeRegistry({"{s}": sst}))[1] == ["Headset (Noise Airwave Max 5)"]
    only_adapter = {"DeviceState": 1, "props": {devices.DESCRIPTION: "Headset",
                                                devices.INTERFACE: "Intel® Smart Sound Technology for Bluetooth® Audio"}}
    name = devices.microphones(FakeRegistry({"{s}": only_adapter}))[1][0]
    assert devices.spoken_name(name) == "headset"                      # "I see your headset just connected"
    assert devices.spoken_name("Headset (Noise Airwave Max 5)") == "Noise Airwave Max 5"


def test_bluetooth_microphones_are_known():
    reg = FakeRegistry({"{a}": LAPTOP, "{b}": HEADSET})
    devices.microphones(reg)
    assert devices.is_bluetooth("Headset (Noise Airwave Max 5)")          # its adapter says Bluetooth
    assert not devices.is_bluetooth("Microphone (Realtek(R) Audio)")
    assert devices.is_bluetooth("Headset (Galaxy Buds2 Hands-Free)")      # the name says so
