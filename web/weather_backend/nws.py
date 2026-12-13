"""Translate the National Weather Service hourly forecast for the default cities."""
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
import json
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .weather import ForecastUnavailable, LegacyForecast

_CITIES = {
    "USCA0273|12797509": ("37.3230,-122.0322", "95014"),
    "USNY0996|2459115": ("40.7128,-74.0060", "10007"),
}
_API = "https://api.weather.gov"
_MAX_JSON = 1024 * 1024
_CACHE_SECONDS = 300
_ICON_CODES = {
    "sct": (29, 30), "bkn": (27, 28), "ovc": (26, 26),
    "skc": (31, 32), "few": (33, 34), "fog": (20, 20), "haze": (21, 21),
    "smoke": (22, 22), "dust": (19, 19), "snow": (16, 16),
    "rain_snow": (5, 5), "rain_sleet": (6, 6), "snow_sleet": (7, 7),
    "sleet": (18, 18), "fzra": (10, 10), "rain_fzra": (10, 10),
    "snow_fzra": (7, 7), "rain": (12, 12), "blizzard": (15, 15),
    "tornado": (0, 0), "hurricane": (2, 2), "tropical_storm": (1, 1),
    "hot": (36, 36), "cold": (25, 25),
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _json(path):
    request = Request(_API + path, headers={
        "Accept": "application/geo+json",
        "User-Agent": "2007.mobile original Weather (https://2007.mobile)",
    })
    with build_opener(_NoRedirect()).open(request, timeout=4) as response:
        payload = response.read(_MAX_JSON + 1)
    if len(payload) > _MAX_JSON:
        raise ValueError("NWS response exceeds byte limit")
    return json.loads(payload)


def _time(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("NWS forecast time has no offset")
    return result


def _minute(value):
    return value.hour * 60 + value.minute


def _icon(period):
    if not period.get("icon"):
        return 3200  # The NWS did not specify a condition.
    codes = urlsplit(period["icon"]).path.rsplit("/", 1)[-1].split(",")
    code = next((code for code in reversed(codes) if not code.isdecimal()), "")
    if code.startswith("tsra"):
        return 4
    if code.startswith("rain_showers"):
        return 11
    if code.startswith("wind_"):
        return 24
    return _ICON_CODES.get(code, (3200, 3200))[period["isDaytime"]]


def _translate(periods, now):
    days = {}
    current = None
    previous_end = None
    for period in periods:
        start, end = _time(period["startTime"]), _time(period["endTime"])
        if end <= now:
            continue
        temp = period["temperature"]
        day = period["isDaytime"]
        if (period["temperatureUnit"] != "F" or type(temp) is not int
                or not -150 <= temp <= 150 or type(day) is not bool
                or end - start != timedelta(hours=1)
                or (previous_end is not None and start != previous_end)):
            raise ValueError("Unexpected NWS forecast period")
        previous_end = end
        if start <= now < end:
            current = start, end, period
        days.setdefault(start.date(), []).append((start, end, period))
    if current is None or len(days) < 6:
        raise ValueError("NWS forecast does not cover the current hour and six dates")
    start, end, period = current
    today = days[start.date()]
    daytime = [_minute(time) for time, _, hourly in today if hourly["isDaytime"]]
    # Hourly daylight bounds, not exact sunrise/sunset or moon data.
    sunrise = min(daytime) if daytime else 1440
    sunset = max(daytime) + 60 if daytime else 1440
    if period["isDaytime"] and sunrise == _minute(start):
        sunrise = max(0, sunrise - 1)
    forecasts = []
    for date in sorted(days)[:6]:
        hours = days[date]
        if hours[-1][1].date() == date:
            raise ValueError("NWS forecast ends before the sixth day is complete")
        _, _, representative = min(hours, key=lambda entry: abs(_minute(entry[0]) - 720))
        temperatures = [hour["temperature"] for _, _, hour in hours]
        forecasts.append((max(temperatures), min(temperatures), _icon(representative)))
    return (LegacyForecast(period["temperature"], _icon(period), _minute(start),
                           sunrise, sunset, tuple(forecasts), start.isoformat()), end)


class NWS:
    source = "NOAA National Weather Service"

    def __init__(self, *, get_json=_json, now=lambda: datetime.now(timezone.utc)):
        self._get_json = get_json
        self._now = now
        self._grids = {}
        self._forecasts = {}

    def matches_zip(self, city, phrase):
        return phrase == _CITIES[city.identifier][1]

    def forecast(self, city):
        identifier = city.identifier
        now = self._now()
        cached = self._forecasts.get(identifier)
        if cached and now < cached[1] and 0 <= (now - cached[0]).total_seconds() < _CACHE_SECONDS:
            return cached[2]
        try:
            grid = self._grids.get(identifier)
            if grid is None:
                point = self._get_json("/points/" + _CITIES[identifier][0])["properties"]
                office, x, y = point["gridId"], point["gridX"], point["gridY"]
                if (not re.fullmatch(r"[A-Z]{3}", office) or type(x) is not int
                        or type(y) is not int or not 0 <= x <= 999 or not 0 <= y <= 999):
                    raise ValueError("Unexpected NWS grid")
                grid = f"/gridpoints/{office}/{x},{y}/forecast/hourly"
            periods = self._get_json(grid)["properties"]["periods"]
            forecast, valid_until = _translate(periods, self._now())
        except (OSError, HTTPException, ValueError, KeyError, TypeError, OverflowError) as error:
            self._grids.pop(identifier, None)
            raise ForecastUnavailable("NWS forecast unavailable") from error
        self._grids[identifier] = grid
        self._forecasts[identifier] = now, valid_until, forecast
        return forecast
