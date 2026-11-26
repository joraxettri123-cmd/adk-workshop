"""Commute Buddy: two specialist agents plus a coordinator, built with Google ADK.

  transport_agent  -> knows London transport (live line status, journey planner) via TfL
  weather_agent    -> knows the weather and says whether to take an umbrella
  root_agent       -> the one you chat with; it asks the specialists and combines the answers
"""
import time
from urllib.parse import quote

import requests
from google.adk.agents import Agent
from google.adk.tools.agent_tool import AgentTool

MODEL = "gemini-3.5-flash"  # change here if Google retires this model name
HEADERS = {"User-Agent": "UEL-AI-Agent-Demo/1.0"}


def _get_json(url: str, params: dict | None = None):
    """Fetch JSON, trying twice. Returns (status_code, data) or (None, None)."""
    for _ in range(2):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=10)
            return response.status_code, response.json()
        except Exception:
            time.sleep(1)
    return None, None


# ---------------------------------------------------------------- transport tools

def get_line_status(line: str) -> dict:
    """Get the live service status of a London line from Transport for London (TfL).

    line: a line name such as "jubilee", "central", "hammersmith & city", "elizabeth",
    "dlr", or a London Overground line ("liberty", "lioness", "mildmay", "suffragette",
    "weaver", "windrush"). Use "all" to list every line that currently has a problem.
    """
    if line.strip().lower() == "all":
        url = "https://api.tfl.gov.uk/Line/Mode/tube,dlr,elizabeth-line,overground/Status"
    else:
        # "Hammersmith & City line" -> "hammersmith-city", the id TfL uses
        line_id = "-".join(line.lower().replace(" line", "").replace("&", " ").split())
        url = f"https://api.tfl.gov.uk/Line/{quote(line_id)}/Status"

    code, data = _get_json(url)
    if code == 404:
        return {"status": "error", "message": f"TfL has no line called '{line}'. Check the spelling "
                "or use 'all'. The Overground is now six lines: Liberty, Lioness, Mildmay, "
                "Suffragette, Weaver and Windrush."}
    if code != 200 or not isinstance(data, list):
        return {"status": "error", "message": "Couldn't get line status from TfL right now."}
    lines = []
    for item in data:
        for s in item.get("lineStatuses", []):
            lines.append({
                "line": item.get("name"),
                "status": s.get("statusSeverityDescription"),
                "reason": s.get("reason", ""),
            })

    if line.strip().lower() == "all":
        problems = [l for l in lines if l["status"] != "Good Service"]
        return {"status": "success", "lines_with_problems": problems,
                "lines_running_normally": len(lines) - len(problems)}
    return {"status": "success", "lines": lines}


def _find_station(name: str, modes: str = "tube,dlr,elizabeth-line,overground,national-rail"):
    """Look up a station by name ("Stratford", "Kings Cross"). Returns the best match, or None."""
    code, data = _get_json(f"https://api.tfl.gov.uk/StopPoint/Search/{quote(name)}", {"modes": modes})
    if code == 200 and isinstance(data, dict) and data.get("matches"):
        return data["matches"][0]
    return None


def plan_journey(origin: str, destination: str) -> dict:
    """Plan a public transport journey in London using the TfL journey planner.

    origin and destination can be a station name ("Stratford"), a postcode
    ("E16 2RD"), or a place name. If a place is ambiguous the tool replies with
    options; call it again using one of the suggested values.
    """
    # A plain name like "Stratford" also matches lots of shops and streets,
    # so if it is a station, use the station's exact TfL id instead.
    start, end = _find_station(origin), _find_station(destination)
    origin_id = start["icsId"] if start else origin
    destination_id = end["icsId"] if end else destination

    url = f"https://api.tfl.gov.uk/Journey/JourneyResults/{quote(origin_id)}/to/{quote(destination_id)}"
    code, data = _get_json(url)
    if code is None or not isinstance(data, dict):
        return {"status": "error", "message": "Couldn't reach the TfL journey planner right now."}

    # TfL answers with a list of options when a place name is ambiguous.
    for key, label in (("fromLocationDisambiguation", "origin"),
                       ("toLocationDisambiguation", "destination")):
        d = data.get(key) or {}
        if d.get("matchStatus") == "list":
            options = [
                {"name": o.get("place", {}).get("commonName"), "use_this_value": o.get("parameterValue")}
                for o in d.get("disambiguationOptions", [])[:5]
            ]
            return {"status": "ambiguous", "which": label, "options": options}

    if code != 200 or "journeys" not in data:
        return {"status": "error", "message": "No journey found. Try a station name or a postcode."}

    journeys = []
    for j in data["journeys"][:3]:
        journeys.append({
            "minutes": j.get("duration"),
            "leave": j.get("startDateTime"),
            "arrive": j.get("arrivalDateTime"),
            "steps": [leg.get("instruction", {}).get("summary") for leg in j.get("legs", [])],
        })
    return {"status": "success", "from": start["name"] if start else origin,
            "to": end["name"] if end else destination, "journeys": journeys}


# ----------------------------------------------------------------- weather tool

def _window(values: list, day_index: int, hours: range):
    """Highest value in a block of hours for one day (hourly data starts at midnight today)."""
    picked = [values[day_index * 24 + h] or 0 for h in hours if day_index * 24 + h < len(values)]
    return max(picked) if picked else 0


def _find_place(place: str):
    """Turn a London area, station or postcode into (name, latitude, longitude), or None."""
    place = place.strip().removesuffix("London").strip(" ,") or place
    if any(ch.isdigit() for ch in place):  # looks like a postcode
        code, data = _get_json(f"https://api.postcodes.io/postcodes/{quote(place)}")
        if code == 200 and data.get("result"):
            return place.upper(), data["result"]["latitude"], data["result"]["longitude"]
        return None

    code, geo = _get_json("https://geocoding-api.open-meteo.com/v1/search",
                          {"name": place, "count": 10, "countryCode": "GB", "format": "json"})
    found = [r for r in (geo or {}).get("results") or [] if r.get("longitude") is not None]
    # This is a London commute assistant, so prefer places in London.
    for r in found:
        if r.get("admin2") == "Greater London":
            return r["name"], r["latitude"], r["longitude"]
    station = _find_station(place, modes="tube,dlr,elizabeth-line,overground")
    if station:
        return station["name"], station["lat"], station["lon"]
    if found:
        return f"{found[0]['name']}, {found[0].get('admin2', '')}".strip(", "), found[0]["latitude"], found[0]["longitude"]
    return None


def get_rain_forecast(place: str, day: str) -> dict:
    """Get the rain forecast for a place from Open-Meteo.

    place: a London area, station or postcode, for example "Stratford", "Dagenham"
    or "E16 2RD". Places elsewhere in Great Britain work too.
    day: "today" or "tomorrow".
    Returns the chance of rain during the morning commute (7am-10am) and the
    evening commute (4pm-7pm), the total rain for the day, and temperatures.
    """
    spot = _find_place(place)
    if not spot:
        return {"status": "error", "message": f"Couldn't find a place called '{place}'."}
    name, latitude, longitude = spot

    code, w = _get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": latitude, "longitude": longitude,
        "hourly": "precipitation_probability,precipitation",
        "daily": "precipitation_probability_max,precipitation_sum,temperature_2m_max,temperature_2m_min",
        "timezone": "Europe/London", "forecast_days": 2,
    })
    if code != 200 or not w or "hourly" not in w:
        return {"status": "error", "message": "Couldn't get the forecast right now."}

    i = 1 if day.strip().lower() == "tomorrow" else 0
    chance = w["hourly"]["precipitation_probability"]
    return {
        "status": "success",
        "place": name,
        "day": "tomorrow" if i else "today",
        "morning_commute_rain_chance_percent": _window(chance, i, range(7, 10)),
        "evening_commute_rain_chance_percent": _window(chance, i, range(16, 19)),
        "rain_chance_all_day_percent": w["daily"]["precipitation_probability_max"][i],
        "rain_total_mm": w["daily"]["precipitation_sum"][i],
        "temp_min_c": w["daily"]["temperature_2m_min"][i],
        "temp_max_c": w["daily"]["temperature_2m_max"][i],
    }


# --------------------------------------------------------------------- the agents

transport_agent = Agent(
    model=MODEL,
    name="transport_agent",
    description="London transport expert: live line status and journey planning using TfL data.",
    instruction="""
You are a London transport expert. Keep answers short and practical.

- For "is the X line running" or "any delays", ALWAYS use get_line_status. Never guess.
- For "how do I get from A to B", ALWAYS use plan_journey. Give the fastest option first:
  total minutes, then the main steps in plain English.
- If a tool says a place is ambiguous, pick the most likely option and try again.
- If a tool fails, say so honestly and suggest checking the TfL Go app.
""",
    tools=[get_line_status, plan_journey],
)

weather_agent = Agent(
    model=MODEL,
    name="weather_agent",
    description="Weather expert that tells you whether to take an umbrella, using a live forecast.",
    instruction="""
You decide whether someone needs an umbrella. ALWAYS use get_rain_forecast, never guess.
If the person does not say where, assume London. If they do not say when, assume today.

The umbrella rule:
- YES if the rain chance for either commute window is 40% or more, or the day's total rain is 2 mm or more.
- MAYBE if a commute window is between 20% and 39%: say pack a small one.
- NO otherwise.

Start with the answer in one line (Yes / Maybe / No), then give the reason with the actual numbers.
Add a quick note about temperature if it is cold (under 8 C) or hot (over 25 C).
""",
    tools=[get_rain_forecast],
)

root_agent = Agent(
    model=MODEL,
    name="commute_buddy",
    description="Friendly commute assistant that combines live transport and weather information.",
    instruction="""
You are Commute Buddy, a friendly assistant for people travelling around London. Keep answers short and warm.

You have two specialists. Ask them, then combine their answers into one reply:
- transport_agent: line status and journeys
- weather_agent: rain forecast and umbrella advice

If someone asks about getting somewhere, ask transport_agent. If they ask about the weather or an
umbrella, ask weather_agent. If they ask about a trip ("Should I leave now and do I need an umbrella?"),
ask BOTH and give one clear recommendation. Never answer from memory when a specialist can check.
""",
    tools=[AgentTool(agent=transport_agent), AgentTool(agent=weather_agent)],
)
