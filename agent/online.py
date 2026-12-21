"""The only code that reads from the internet, and only after the user said yes.

Fetching itself goes through `System.fetch` (the one door to the outside); this module
builds the URLs and turns the replies into short text the model can answer from.
"""
import html
import json
import re
import urllib.parse

SEARCH_URL = "https://html.duckduckgo.com/html/?q={query}"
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


def format_search(query, results):
    lines = [f'Web results for "{query}". Answer the user from these in one or two sentences '
             "and say which site the answer comes from:"]
    for r in results:
        site = urllib.parse.urlparse(r["url"]).netloc.removeprefix("www.")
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
