"""24 Dec: asked to search the internet with the Wi-Fi off, Jarvis tried several sites and
opened a browser page that couldn't load. Now he checks first and says what's wrong (the
Wi-Fi is off, not connected, ...). He never turns the Wi-Fi on himself."""
import urllib.error

import pytest

from agent import guardrails, network
from tests.test_online import make_tools

WIFI_OFF = {"online": False, "connected": [], "wifi": "off", "known": True}
NOT_CONNECTED = {"online": False, "connected": [], "wifi": "disconnected", "known": True}
ON_WIFI_NO_INTERNET = {"online": False, "connected": ["Wi-Fi"], "wifi": "connected", "known": True}


def test_explain_says_what_is_wrong():
    what = "search the internet for cricket scores"
    assert network.explain({"online": True}, what) is None
    assert network.explain(WIFI_OFF, what).startswith("Your Wi-Fi is turned off, so I can't search the internet for cricket")
    assert "network icon at the bottom right" in network.explain(WIFI_OFF, what)
    assert "not connected to a network" in network.explain(NOT_CONNECTED, what)
    assert "turned off in Windows" in network.explain({"online": False, "connected": [], "wifi": "disabled", "known": True}, what)
    assert "no Wi-Fi and no cable" in network.explain({"online": False, "connected": [], "wifi": None, "known": True}, what)
    assert "can't reach the internet" in network.explain({"online": False, "connected": [], "wifi": None, "known": False}, what)
    assert network.explain(ON_WIFI_NO_INTERNET, what) is None          # connected: worth trying (a proxy may work)


def test_wifi_off_search_says_so_at_once(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    system.network = WIFI_OFF
    result = tools.call("web_search", {"query": "cricket scores"})
    assert result.text.startswith("Your Wi-Fi is turned off")
    assert asked == []                                                  # no "Can I search the web?" first
    assert not [d for d in system.done if d[0] in ("fetch", "open")]   # nothing tried, no dead browser tab


def test_weather_and_youtube_say_so_too(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    system.network = NOT_CONNECTED
    assert "not connected to a network, so I can't check the weather for Hyderabad" in \
        tools.call("get_weather", {"place": "Hyderabad"}).text
    assert "so I can't play lofi beats on YouTube" in tools.call("play_video", {"query": "lofi beats"}).text
    assert asked == [] and not system.done


def test_connected_but_nothing_answers(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path, pages={})
    system.network = ON_WIFI_NO_INTERNET

    def no_answer(url, timeout=10):
        system.record("fetch", url)
        raise urllib.error.URLError("timed out")
    system.fetch = no_answer
    result = tools.call("web_search", {"query": "cricket scores"})
    assert result.text.startswith("You're connected to Wi-Fi, but the internet isn't reachable")
    assert not [d for d in system.done if d[0] == "open"]


def test_online_search_still_works(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    result = tools.call("web_search", {"query": "node 22 release"})
    assert "Node.js 22 release" in result.text and asked


@pytest.mark.parametrize("command", ["netsh interface set interface Wi-Fi enable", "Enable-NetAdapter -Name Wi-Fi",
                                     "netsh wlan connect name=Home", "Disable-NetAdapter Ethernet"])
def test_he_never_switches_the_network(command):
    with pytest.raises(guardrails.Blocked, match="your call, not mine"):
        guardrails.Policy({}).check_command(command)


@pytest.mark.parametrize("command", ["netsh wlan show interfaces", "Get-NetAdapter", "ipconfig /all"])
def test_looking_at_the_network_is_fine(command):
    guardrails.Policy({}).check_command(command)
