"""Exercise the public WSGI entrypoint with the Vercel project root on PYTHONPATH."""
from datetime import timedelta
from io import BytesIO
import unittest
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator
from xml.etree import ElementTree as ET

from api import weather
from tools.legacy_services.test_nws import MockNWS
from weather_backend.nws import NWS


class PublicWeatherRouteTests(unittest.TestCase):
    def setUp(self):
        self.noaa = MockNWS()
        provider = NWS(get_json=self.noaa.get, now=lambda: self.noaa.now)
        override = patch.object(weather, "LIVE_PROVIDER", provider)
        override.start()
        self.addCleanup(override.stop)

    def request(self, body=b"1", **overrides):
        environ = {}
        setup_testing_defaults(environ)
        environ.update(REQUEST_METHOD="POST", PATH_INFO="/api/weather", QUERY_STRING="",
                       HTTP_HOST="2007.mobile", HTTP_ORIGIN="https://2007.mobile",
                       HTTP_X_WEATHER_BRIDGE="1", CONTENT_LENGTH=str(len(body)))
        environ.update({"wsgi.input": BytesIO(body), "wsgi.url_scheme": "https"})
        environ.update(overrides)
        result = {}

        def start_response(status, headers, exc_info=None):
            result.update(status=int(status.split()[0]), headers=dict(headers))

        response = validator(weather.app)(environ, start_response)
        try:
            result["body"] = b"".join(response)
        finally:
            response.close()
        return result

    def test_fixed_cities_and_selector_order(self):
        for selector, cities in (
            (b"1", ["Cupertino"]), (b"2", ["New York"]),
            (b"3", ["Cupertino", "New York"]), (b"4", ["New York", "Cupertino"]),
        ):
            result = self.request(selector)
            self.assertEqual(result["status"], 200)
            self.assertEqual(result["headers"]["Cache-Control"], "no-store")
            self.assertEqual(result["headers"]["Content-Type"], "text/xml; charset=utf-8")
            self.assertNotIn("Access-Control-Allow-Origin", result["headers"])
            self.assertLessEqual(len(result["body"]), 4064)
            xml = ET.fromstring(result["body"])
            self.assertEqual(xml.get("demo"), "false")
            self.assertEqual(xml.get("source"), "NOAA National Weather Service")
            self.assertEqual([item.get("city") for item in xml.findall(".//location")], cities)
        self.assertEqual(len(self.noaa.paths), 4)

    def test_rejects_arbitrary_input_without_contacting_noaa(self):
        for body, overrides, status in (
            (b"1", {"REQUEST_METHOD": "GET"}, 405),
            (b"1", {"REQUEST_METHOD": "OPTIONS"}, 405),
            (b"1", {"HTTP_HOST": "other.example"}, 403),
            (b"1", {"HTTP_ORIGIN": "https://other.example"}, 403),
            (b"1", {"HTTP_X_WEATHER_BRIDGE": "0"}, 403),
            (b"1", {"QUERY_STRING": "lat=37&lon=-122"}, 400),
            (b"1", {"CONTENT_LENGTH": "01"}, 400),
            (b"1", {"HTTP_TRANSFER_ENCODING": "chunked"}, 400),
            (b"", {}, 400),
            (b"5", {}, 400),
            (b"https://untrusted.example", {}, 400),
        ):
            self.assertEqual(self.request(body, **overrides)["status"], status)
        self.assertEqual(self.noaa.paths, [])

    def test_upstream_failure_after_cache_expires_never_returns_demo(self):
        self.assertEqual(self.request()["status"], 200)
        self.noaa.now += timedelta(minutes=6)
        self.noaa.failure = True
        response = self.request()
        self.assertEqual(response["status"], 503)
        self.assertEqual(response["body"], b"")
