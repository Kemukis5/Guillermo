"""Gets the forecast and official alerts straight from Open-Meteo and weather.gov, so Claude can answer at once."""
import concurrent.futures
import datetime
import json
import re
import time
import urllib.request

ABOUT = re.compile(r"\b(?:weather|forecast|temperatures?|degrees|how (?:cold|hot|warm|chilly)|cold|hot|warm|chilly|cool|rain\w*|umbrella|snow\w*|"
                   r"wind\w*|gusts?|u\.?v|humid\w*|sunny|sunscreen|cloud(?:y|s)?|storm\w*|freez\w*|frost|jacket|coat|sweater|"
                   r"feels? like|outside|high|low)\b", re.I)
SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
       65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
       77: "snow grains", 80: "light showers", 81: "showers", 82: "violent showers", 85: "snow showers",
       86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}
FORECAST = ("https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}"
            "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m,wind_gusts_10m"
            "&hourly=temperature_2m,apparent_temperature,precipitation_probability,wind_gusts_10m,uv_index,weather_code"
            "&daily=weather_code,apparent_temperature_max,apparent_temperature_min,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,uv_index_max,wind_gusts_10m_max"
            "&forecast_days=7&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=auto")
ALERTS = "https://api.weather.gov/alerts/active?point={},{}"
KEEP = 600                           # seconds a forecast stays good
pool = concurrent.futures.ThreadPoolExecutor(4)
kept = {}


def fetch(url, timeout=4):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "voice-assistant"}), timeout=timeout) as r:
        return json.load(r)


def say_time(t):
    return f"{t:%a %b} {t.day}, {t.hour % 12 or 12}{f':{t:%M}' if t.minute else ''} {t:%p}"


def lines(d, alerts, place, now=None):
    """Both answers as short lines of facts. alerts is None when they could not be opened."""
    zone = datetime.timezone(datetime.timedelta(seconds=d["utc_offset_seconds"]))
    now = now or datetime.datetime.now(zone).replace(tzinfo=None)
    c, h, y = d["current"], d["hourly"], d["daily"]
    out = [f"Place: {place}. All temperatures in Fahrenheit, wind in mph, local time.",
           f"Now: {c['temperature_2m']:.0f}, feels like {c['apparent_temperature']:.0f}, {SKY.get(c['weather_code'], 'unknown sky')}, "
           f"wind {c['wind_speed_10m']:.0f}, gusts {c['wind_gusts_10m']:.0f}"]
    keys = ("temperature_2m", "apparent_temperature", "precipitation_probability", "wind_gusts_10m", "uv_index", "weather_code")
    hours = [(datetime.datetime.fromisoformat(t), *v) for t, *v in zip(h["time"], *(h[k] for k in keys)) if None not in v]
    # Tonight runs from 6 PM to 8 AM; before 8 AM it is the night still going on.
    evening = (now - datetime.timedelta(hours=8)).replace(hour=18, minute=0, second=0, microsecond=0)
    night = [x for x in hours if max(evening, now - datetime.timedelta(hours=1)) <= x[0] <= evening + datetime.timedelta(hours=14)]
    if night:
        low, feels = min(night, key=lambda x: x[1]), min(night, key=lambda x: x[2])
        out.append(f"Tonight: low {low[1]:.0f} at {say_time(low[0])}; lowest feels like {feels[2]:.0f} at {say_time(feels[0])}; "
                   f"rain chance up to {max(x[3] for x in night):.0f}%; gusts up to {max(x[4] for x in night):.0f}")
    today = [x for x in hours if x[0].date() == now.date()]
    if today:
        peak = max(today, key=lambda x: x[5])
        out.append(f"Today's peak UV: {peak[5]:.0f} at {say_time(peak[0])}")
    for i, day in enumerate(y["time"]):
        date = datetime.date.fromisoformat(day)
        name = {0: "Today", 1: "Tomorrow"}.get((date - now.date()).days, "")
        v = {k: y[k][i] for k in y if k != "time"}
        if None in v.values():
            continue
        out.append(f"{name + ', ' if name else ''}{date:%A %b} {date.day}: {SKY.get(v['weather_code'], 'unknown sky')}, "
                   f"high {v['temperature_2m_max']:.0f}, low {v['temperature_2m_min']:.0f}, "
                   f"feels like high {v['apparent_temperature_max']:.0f}, low {v['apparent_temperature_min']:.0f}, "
                   f"rain {v['precipitation_probability_max']:.0f}%, UV {v['uv_index_max']:.0f}, gusts {v['wind_gusts_10m_max']:.0f}")
    out.append("By hour (temperature/feels like/rain chance): " + "; ".join(
        f"{t:%a} {t.hour % 12 or 12} {t:%p} {a:.0f}/{b:.0f}/{r:.0f}%" for t, a, b, r, *_ in hours
        if now - datetime.timedelta(hours=1) < t < now + datetime.timedelta(hours=36)))
    if alerts is None:
        out.append("Official alerts: could not be checked")
    else:
        found = []
        for f in alerts:
            p = f["properties"]
            start, end = (datetime.datetime.fromisoformat(t).astimezone(zone) if t else None
                          for t in (p.get("onset") or p.get("effective"), p.get("ends") or p.get("expires")))
            found.append(p["event"] + (f" from {say_time(start)}" if start else "") + (f" until {say_time(end)}" if end else ""))
        out.append("Official alerts: " + ("; ".join(dict.fromkeys(found)) or "none"))
    return "\n".join(out)


def places(request, known):
    """Which of the known places to fetch: the ones named, or the first one, home, for weather with no such name."""
    named = [p for p in known if re.search(rf"\b{re.escape(p[2].split(',')[0])}\b", request, re.I)]
    return named or (known[:1] if ABOUT.search(request) else [])


def _get(lat, lon, place):
    old = kept.get((lat, lon))
    if old and time.time() - old[0] < KEEP:
        return lines(old[1], old[2], place)
    alerts = pool.submit(fetch, ALERTS.format(lat, lon))
    forecast = fetch(FORECAST.format(lat, lon))
    try:
        found = alerts.result(timeout=2)["features"]
    except Exception:
        found = None
    text = lines(forecast, found, place)
    if found is not None:
        kept[lat, lon] = time.time(), forecast, found
    return text


def ask(lat, lon, place):
    """Start fetching now; .result() has the facts."""
    return pool.submit(_get, lat, lon, place)
