"""Web search and weather, with saved sample replies instead of the internet."""
import json

from agent import online
from agent.actions import DryRunSystem, Tools
from agent.core import Agent
from tests.test_agent import ScriptedOllama, tool_call

SEARCH_PAGE = """
<div class="result results_links"><h2 class="result__title">
<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fnodejs.org%2Fen%2Fblog%2Frelease&amp;rut=abc">Node.js <b>22</b> release</a></h2>
<a class="result__snippet" href="x">Node.js 22.12.0 is the latest LTS &amp; ready.</a></div>
<div class="result result--ad"><a rel="nofollow" class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a>
<a class="result__snippet" href="y">Buy things</a></div>
<div class="result"><a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.example.com%2Fnode">Example</a>
<a class="result__snippet" href="z">Another <b>snippet</b></a></div>
"""
GEOCODE = json.dumps({"results": [{"name": "Hyderabad", "admin1": "Telangana", "country": "India",
                                   "latitude": 17.38, "longitude": 78.46}]})
FORECAST = json.dumps({
    "current_units": {"temperature_2m": "°C"},
    "current": {"temperature_2m": 27.4, "apparent_temperature": 29.1, "relative_humidity_2m": 61,
                "weather_code": 2, "wind_speed_10m": 8.2},
    "daily": {"temperature_2m_max": [31.2], "temperature_2m_min": [20.6], "precipitation_probability_max": [10]},
})
PAGES = {"html.duckduckgo.com": SEARCH_PAGE, "geocoding-api": GEOCODE, "api.open-meteo.com": FORECAST}


def make_tools(settings, tmp_path, yes=True, pages=PAGES):
    system = DryRunSystem(echo=False, pages=pages)
    asked = []
    tools = Tools(settings, system=system, confirm=lambda q: (asked.append(q), yes)[1], root=tmp_path)
    return tools, system, asked


def test_parse_search_skips_ads_and_decodes_links():
    results = online.parse_search(SEARCH_PAGE)
    assert results == [
        {"title": "Node.js 22 release", "url": "https://nodejs.org/en/blog/release",
         "snippet": "Node.js 22.12.0 is the latest LTS & ready."},
        {"title": "Example", "url": "https://www.example.com/node", "snippet": "Another snippet"},
    ]
    text = online.format_search("node 22", results)
    assert "- Node.js 22 release (nodejs.org): Node.js 22.12.0 is the latest LTS & ready." in text
    assert "(example.com)" in text


def test_web_search_returns_results_for_the_model(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    result = tools.call("web_search", {"query": "latest node version"})
    assert result.ok and result.info and "nodejs.org" in result.text
    assert system.done == [("fetch", "https://html.duckduckgo.com/html/?q=latest+node+version")]


def test_weather(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    result = tools.call("get_weather", {"place": "Hyderabad"})
    assert asked == ["I want to check the weather for Hyderabad online (open-meteo.com). OK?"]
    assert result.ok and result.info
    assert result.text.startswith("Weather in Hyderabad, Telangana, India right now: 27°C (feels like 29°C), "
                                  "partly cloudy, humidity 61%, wind 8 km/h. Today: 21 to 31°C, 10% chance of rain.")
    assert [kind for kind, _ in system.done] == ["fetch", "fetch"]


def test_weather_declined_or_unknown_place(settings, tmp_path):
    tools, system, _ = make_tools(settings, tmp_path, yes=False)
    assert tools.call("get_weather", {"place": "Hyderabad"}).text == "OK, I won't check."
    assert system.done == []
    tools, _, _ = make_tools(settings, tmp_path, pages={"geocoding-api": json.dumps({})})
    assert not tools.call("get_weather", {"place": "Atlantis"}).ok


def test_agent_answers_from_the_weather(settings, tmp_path):
    tools, _, _ = make_tools(settings, tmp_path)
    client = ScriptedOllama(("", [tool_call("get_weather", place="Hyderabad")]),
                            ("It's 27°C and partly cloudy in Hyderabad.", []))
    reply = Agent(settings, tools, client).handle("whats the weather in hyderabad")
    assert reply.text == "It's 27°C and partly cloudy in Hyderabad."
    assert "27°C" in client.sent[1]["messages"][-1]["content"]
