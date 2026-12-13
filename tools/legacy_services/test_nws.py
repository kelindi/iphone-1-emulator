"""Verify live-data translation against synthetic NWS responses, without network."""
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from xml.etree import ElementTree as ET

from tools.legacy_services.browser import BrowserWeatherServer
from tools.legacy_services.server import WeatherServer
from web.weather_backend.nws import NWS
from web.weather_backend.relay import WEATHER_PATH
from web.weather_backend.weather import CITIES, ForecastUnavailable, respond

FIXTURES = Path(__file__).with_name("fixtures")
FORECAST = (FIXTURES / "forecast-request.xml").read_bytes()
SEARCH = (FIXTURES / "search-request.xml").read_bytes()
START = datetime(2026, 12, 13, 2, tzinfo=timezone(timedelta(hours=-8)))


def hourly(temperature):
    periods = []
    for hour in range(144):
        start = START + timedelta(hours=hour)
        day = 6 <= start.hour < 18
        periods.append({
            "startTime": start.isoformat(),
            "endTime": (start + timedelta(hours=1)).isoformat(),
            "temperatureUnit": "F",
            "temperature": temperature + start.hour,
            "isDaytime": day,
            "icon": "https://api.weather.gov/icons/land/day/sct" if day
                    else "https://api.weather.gov/icons/land/night/rain,60?size=small",
        })
    return {"properties": {"periods": periods}}


class MockNWS:
    def __init__(self):
        self.paths = []
        self.now = START + timedelta(minutes=15)
        self.failure = False
        self.hourly = {"MTR": hourly(43), "OKX": hourly(30)}

    def get(self, path):
        self.paths.append(path)
        if self.failure:
            raise TimeoutError("NWS timed out")
        office = "MTR" if "MTR" in path or path.startswith("/points/37.") else "OKX"
        if path.startswith("/points/"):
            return {"properties": {"gridId": office, "gridX": 12, "gridY": 34,
                                   "forecastHourly": "https://untrusted.example"}}
        return self.hourly[office]


class NWSContract(unittest.TestCase):
    def setUp(self):
        self.upstream = MockNWS()
        self.provider = NWS(get_json=self.upstream.get, now=lambda: self.upstream.now)

    def test_browser_only_accepts_local_city_selectors_and_never_serves_demo_weather(self):
        with TemporaryDirectory() as directory:
            image = Path(directory) / "phone.img"
            image.write_bytes(b"guest image")
            with BrowserWeatherServer(0, image, self.provider) as server:
                running = threading.Thread(target=server.serve_forever)
                running.start()
                connection = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                self.addCleanup(running.join)
                origin = f"http://127.0.0.1:{server.server_port}"
                headers = {"Origin": origin, "X-Weather-Bridge": "1"}
                try:
                    connection.request("GET", "/manifest.json")
                    manifest = connection.getresponse()
                    self.assertEqual(manifest.status, 200)
                    self.assertIn(b'"liveWeather": true', manifest.read())
                    for path, body, extra, expected in (
                        (WEATHER_PATH, b"4", {"Origin": "https://other.example"}, 403),
                        (WEATHER_PATH, b"4", {"Host": "other.example"}, 403),
                        (WEATHER_PATH, b"0", {}, 400),
                        (WEATHER_PATH, FORECAST, {}, 400),
                        ("/dgw", b"1", {}, 404),
                    ):
                        connection.request("POST", path, body, {**headers, **extra})
                        response = connection.getresponse()
                        self.assertEqual(response.status, expected)
                        response.read()
                    self.assertEqual(self.upstream.paths, [])
                    connection.request("POST", WEATHER_PATH, b"4", headers)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    root = ET.fromstring(response.read())
                    self.assertEqual(root.get("demo"), "false")
                    self.assertEqual([item.get("city") for item in root.findall(".//location")],
                                     ["New York", "Cupertino"])
                    self.upstream.now += timedelta(minutes=6)
                    self.upstream.failure = True
                    connection.request("POST", WEATHER_PATH, b"1", headers)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 503)
                    self.assertEqual(response.read(), b"")
                finally:
                    connection.close()
                    server.shutdown()

    def test_original_forecast_envelope_carries_real_value_fields(self):
        root = ET.fromstring(respond(FORECAST, provider=self.provider))
        self.assertEqual(root.attrib, {"demo": "false", "source": "NOAA National Weather Service",
                                       "basis": "hourly forecast"})
        self.assertEqual(root.find("result").get("id"), "30")
        cities = root.findall("./result/list/item")
        self.assertEqual(len(cities), 2)
        for city, expected in zip(cities, (45, 32)):
            self.assertEqual(city.find("condition").attrib, {
                "temp": str(expected), "code": "12", "time": "120",
                "validAt": START.isoformat(),
            })
            self.assertEqual(len(city.findall("forecast")), 6)
            self.assertEqual(city.find("forecast").attrib, {
                "high": str(expected + 21), "low": str(expected), "code": "30",
            })
            self.assertEqual(city.find("astronomy").get("sunrise"), "360")
            self.assertEqual(city.find("astronomy").get("sunset"), "1080")
        self.assertEqual(self.upstream.paths, [
            "/points/37.3230,-122.0322", "/gridpoints/MTR/12,34/forecast/hourly",
            "/points/40.7128,-74.0060", "/gridpoints/OKX/12,34/forecast/hourly",
        ])

    def test_zip_search_resolves_original_identity_without_forwarding_query(self):
        body = SEARCH.replace(b"Cupertino", b"95014")
        self.assertEqual(ET.fromstring(respond(body, provider=self.provider))
                         .findtext("./result/list/item/id"), CITIES[0].identifier)
        unknown = SEARCH.replace(b"Cupertino", b"94103")
        self.assertIsNone(ET.fromstring(respond(unknown, provider=self.provider))
                          .find("./result/list/item"))
        self.assertEqual(self.upstream.paths, [])

    def test_cache_is_short_and_cannot_cross_hour_boundary(self):
        self.upstream.now = START + timedelta(minutes=58)
        first = self.provider.forecast(CITIES[0])
        self.assertEqual(first, self.provider.forecast(CITIES[0]))
        self.assertEqual(len(self.upstream.paths), 2)
        self.upstream.now = START + timedelta(hours=1)
        self.assertEqual(self.provider.forecast(CITIES[0]).temperature, first.temperature + 1)
        self.assertEqual(len(self.upstream.paths), 3)
        self.upstream.now += timedelta(minutes=5)
        self.provider.forecast(CITIES[0])
        self.assertEqual(len(self.upstream.paths), 4)

    def test_rejects_incomplete_and_malformed_forecast(self):
        periods = self.upstream.hourly["MTR"]["properties"]["periods"]
        for incomplete in (periods[:120], periods[:128], periods[:6] + periods[7:]):
            self.upstream.hourly["MTR"]["properties"]["periods"] = incomplete
            with self.assertRaises(ForecastUnavailable):
                self.provider.forecast(CITIES[0])
        self.upstream.hourly["MTR"]["properties"]["periods"] = periods
        periods[0]["temperatureUnit"] = "C"
        with self.assertRaises(ForecastUnavailable):
            self.provider.forecast(CITIES[0])

    def test_live_loopback_http_does_not_fall_back_to_demo(self):
        with WeatherServer(("127.0.0.1", 0), self.provider) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post():
                    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        connection.request("POST", "/dgw?imei=synthetic&t=0&apptype=weather",
                                           FORECAST, {"Content-Type": "text/xml"})
                        response = connection.getresponse()
                        return response.status, response.getheader("X-IPhone-Demo"), response.read()
                    finally:
                        connection.close()

                status, demo, body = post()
                self.assertEqual(status, 200)
                self.assertIsNone(demo)
                self.assertNotIn(b"synthetic", body)
                self.assertEqual(ET.fromstring(body).get("demo"), "false")
                self.upstream.now += timedelta(minutes=6)
                self.upstream.failure = True
                self.assertEqual(post(), (503, None, b"NWS forecast unavailable\n"))
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
