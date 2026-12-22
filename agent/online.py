"""The only code that reads from the internet, and only after the user said yes.

Fetching itself goes through `System.fetch` (the one door to the outside); this module
builds the URLs and turns the replies into short text the model can answer from.
"""
import html
import json
import re
import urllib.parse

SEARCH_URL = "https://html.duckduckgo.com/html/?q={query}"
BING_RSS_URL = "https://www.bing.com/search?format=rss&setlang=en&q={query}"
NEWS_RSS_URL = "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
# clearly news ("latest news", "headlines"), not just "latest" ("latest node version")
NEWS_WORDS = re.compile(r"\b(?:news|headlines?|breaking|what'?s happening|latest updates?|current affairs)\b", re.I)
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search?name={place}&count=1&language=en&format=json"
FORECAST_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
    "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
    "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&timezone=auto&forecast_days=1&temperature_unit={unit}"
)

# WMO weather codes, as used by Open-Meteo
WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}


def _text(fragment):
    """HTML fragment -> plain text."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", fragment)).split())


def search_url(query):
    return SEARCH_URL.format(query=urllib.parse.quote_plus(query))


def parse_search(page, limit=5):
    """DuckDuckGo's HTML results page -> [{"title", "url", "snippet"}]."""
    links = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S)
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', page, re.S)
    results = []
    for (href, title), snippet in zip(links, snippets):
        href = html.unescape(href)
        if "duckduckgo.com/y.js" in href:  # adverts
            continue
        real = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0]
        results.append({"title": _text(title), "url": real, "snippet": _text(snippet)})
        if len(results) == limit:
            break
    return results


# ---------------------------------------------------------------- RSS sources (made for programs)

def _rss_items(text):
    """<item> blocks of an RSS feed -> [{tag: text}] (regex, so no XML entity tricks apply)."""
    items = []
    for block in re.findall(r"<item\b.*?>(.*?)</item>", text, re.S | re.I):
        item = {}
        for tag in ("title", "link", "description", "pubDate", "source"):
            m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", block, re.S | re.I)
            if m:
                value = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", m.group(1).strip(), flags=re.S)
                item[tag] = _text(html.unescape(value))
        items.append(item)
    return items


def parse_bing_rss(text, limit=5):
    """Bing's results as RSS -> [{"title", "url", "snippet"}]."""
    return [{"title": i.get("title", ""), "url": i.get("link", ""), "snippet": i.get("description", "")}
            for i in _rss_items(text) if i.get("title") and i.get("link")][:limit]


def parse_news_rss(text, limit=6):
    """Google News RSS -> results whose snippet says who reported it and when."""
    results = []
    for i in _rss_items(text):
        if not i.get("title"):
            continue
        source = i.get("source", "")
        title = i["title"]
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        when = re.sub(r"\s+\d{2}:\d{2}:\d{2}.*$", "", i.get("pubDate", ""))       # "Mon, 21 Dec 2026"
        results.append({"title": title, "url": i.get("link", ""),
                        "snippet": ", ".join(x for x in (source, when) if x), "site": source})
        if len(results) == limit:
            break
    return results


STOP = {"the", "and", "for", "with", "what", "which", "who", "how", "when", "where", "latest", "recent", "new",
        "best", "top", "list", "of", "in", "on", "is", "are", "a", "an", "to", "me", "about", "from"}


def relevant(query, results):
    """Results that mention at least one real word of the search (a feed sometimes answers
    with general headlines instead)."""
    words = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3 and w not in STOP}
    if not words:
        return results
    return [r for r in results if words & set(re.findall(r"[a-z0-9]+", f"{r['title']} {r['snippet']}".lower()))]


def search_plan(query):
    """Where to look, in order: [(name, url, parser)]. News questions go to Google News first."""
    q = urllib.parse.quote_plus(query)
    bing = ("Bing", BING_RSS_URL.format(query=q), parse_bing_rss)
    ddg = ("DuckDuckGo", SEARCH_URL.format(query=q), parse_search)
    news = ("Google News", NEWS_RSS_URL.format(query=q), parse_news_rss)
    return [news, bing, ddg] if NEWS_WORDS.search(query) else [bing, ddg, news]


def format_search(query, results):
    lines = [f'Web results for "{query}". Answer the user from these in one or two sentences '
             "and say which site the answer comes from:"]
    for r in results:
        site = r.get("site") or urllib.parse.urlparse(r["url"]).netloc.removeprefix("www.")
        lines.append(f"- {r['title']} ({site}): {r['snippet']}")
    return "\n".join(lines)


def geocode_url(place):
    return GEOCODE_URL.format(place=urllib.parse.quote(place))


def parse_geocode(text):
    """Open-Meteo geocoding reply -> {"name", "lat", "lon"} for the best match, or None."""
    results = json.loads(text).get("results") or []
    if not results:
        return None
    r = results[0]
    name = ", ".join(part for part in (r.get("name"), r.get("admin1"), r.get("country")) if part)
    return {"name": name, "lat": r["latitude"], "lon": r["longitude"]}


def forecast_url(lat, lon, unit="celsius"):
    return FORECAST_URL.format(lat=lat, lon=lon, unit="fahrenheit" if unit.startswith("f") else "celsius")


def format_weather(place_name, text):
    data = json.loads(text)
    now, day, units = data["current"], data["daily"], data.get("current_units", {})
    deg = units.get("temperature_2m", "°C")
    sky = WEATHER_CODES.get(now.get("weather_code"), "unknown conditions")
    rain = day.get("precipitation_probability_max", [None])[0]
    parts = [
        f"Weather in {place_name} right now: {now['temperature_2m']:.0f}{deg}"
        f" (feels like {now['apparent_temperature']:.0f}{deg}), {sky},"
        f" humidity {now['relative_humidity_2m']:.0f}%, wind {now['wind_speed_10m']:.0f} km/h.",
        f"Today: {day['temperature_2m_min'][0]:.0f} to {day['temperature_2m_max'][0]:.0f}{deg}"
        + (f", {rain:.0f}% chance of rain." if rain is not None else "."),
        "Source: open-meteo.com. Answer the user in one or two short sentences.",
    ]
    return " ".join(parts)


# ---------------------------------------------------------------- YouTube: play the top result

YOUTUBE_SEARCH = "https://www.youtube.com/results?search_query={query}"


def youtube_search_url(query):
    return YOUTUBE_SEARCH.format(query=urllib.parse.quote_plus(query))


def first_video(page):
    """YouTube's results page -> (video_id, title) of the first real video, or None.
    The page embeds its results as JSON; ads and shorts are separate kinds, so the first
    "videoRenderer" is the top result."""
    m = re.search(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"',
                  page, re.S)
    if m:
        title = json.loads(f'"{m.group(2)}"')
        return m.group(1), title
    m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', page)
    return (m.group(1), None) if m else None
