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
    assert system.done == [("fetch", "https://www.bing.com/search?format=rss&setlang=en&q=latest+node+version"),
                           ("fetch", "https://html.duckduckgo.com/html/?q=latest+node+version")]   # Bing first, then DDG
    assert result.data["source"] == "DuckDuckGo"


def test_weather(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    result = tools.call("get_weather", {"place": "Hyderabad"})
    assert asked == ["Can I check the weather for Hyderabad online, on open-meteo.com?"]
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


BING_RSS = """<?xml version="1.0" encoding="utf-8" ?><rss version="2.0"><channel><title>Bing: top movies 2026</title>
<item><title>Best Movies of 2026 &amp; So Far</title><link>https://www.imdb.com/list/2026</link>
<description>The top-rated films of 2026, ranked by &lt;b&gt;fans&lt;/b&gt;.</description><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>2026 box office</title><link>https://www.boxofficemojo.com/year/2026/</link><description>Box office numbers for 2026.</description></item>
</channel></rss>"""
NEWS_RSS = """<rss version="2.0"><channel><title>"latest news" - Google News</title>
<item><title>Monsoon session ends early - The Hindu</title><link>https://news.google.com/rss/articles/abc</link>
<pubDate>Mon, 21 Dec 2026 06:30:00 GMT</pubDate><description>&lt;a href="x"&gt;Monsoon&lt;/a&gt;</description>
<source url="https://www.thehindu.com">The Hindu</source></item>
<item><title><![CDATA[India win the series 3-1 - ESPNcricinfo]]></title><link>https://news.google.com/rss/articles/def</link>
<pubDate>Sun, 20 Dec 2026 18:00:00 GMT</pubDate><source url="https://www.espncricinfo.com">ESPNcricinfo</source></item>
</channel></rss>"""
ROBOT_CHECK = "<html><body><div class='anomaly-modal'>Please complete the following challenge</div></body></html>"


def test_rss_parsers():
    assert online.parse_bing_rss(BING_RSS)[0] == {
        "title": "Best Movies of 2026 & So Far", "url": "https://www.imdb.com/list/2026",
        "snippet": "The top-rated films of 2026, ranked by fans."}
    news = online.parse_news_rss(NEWS_RSS)
    assert news[0]["title"] == "Monsoon session ends early" and news[0]["snippet"] == "The Hindu, Mon, 21 Dec 2026"
    assert news[1]["title"] == "India win the series 3-1" and news[1]["site"] == "ESPNcricinfo"
    assert "(The Hindu)" in online.format_search("latest news", news)


def test_news_questions_go_to_google_news_first():
    assert [name for name, _, _ in online.search_plan("latest news")] == ["Google News", "Bing", "DuckDuckGo"]
    assert [name for name, _, _ in online.search_plan("top 10 movies of 2026")] == ["Bing", "DuckDuckGo", "Google News"]
    assert online.search_plan("latest node version")[0][0] == "Bing"
    assert online.search_plan("cricket headlines today")[0][0] == "Google News"


def test_blocked_source_falls_through_to_the_next(settings, tmp_path):
    pages = {"www.bing.com": "<html>no rss here</html>", "html.duckduckgo.com": ROBOT_CHECK, "news.google.com": NEWS_RSS}
    tools, system, asked = make_tools(settings, tmp_path, pages=pages)
    result = tools.call("web_search", {"query": "top 10 movies of 2026"})
    assert result.ok and result.info and result.data["source"] == "Google News"
    assert len(result.data["problems"]) == 2 and "Bing: no results" in result.data["problems"][0]


def test_all_blocked_opens_the_browser_and_says_why(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path, pages={"duckduckgo": ROBOT_CHECK})
    result = tools.call("web_search", {"query": "latest news"})
    assert "opened the search" in result.text and ("open", "https://duckduckgo.com/?q=latest+news") in system.done
    assert any("no internet in tests" in p for p in result.data["problems"])     # the fetch errors are kept
