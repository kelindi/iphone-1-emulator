"""Fixed-city HTTP bridge; no guest URLs, headers, or location reach NOAA."""
from http.server import BaseHTTPRequestHandler
from xml.etree import ElementTree as ET

from .nws import NWS
from .weather import CITIES, ForecastUnavailable, respond

WEATHER_PATH = "/api/weather"
MAX_XML_BYTES = 4064
CITY_CHOICES = (CITIES[:1], CITIES[1:], CITIES, CITIES[::-1])
LIVE_PROVIDER = NWS()


def forecast_request(selected):
    request = ET.Element("request", api="weather", apiver="1.0.0")
    query = ET.SubElement(request, "query", type="getforecastbylocationid", id="30")
    cities = ET.SubElement(query, "list")
    for city in selected:
        ET.SubElement(cities, "id").text = city.identifier
    ET.SubElement(query, "language").text = "en"
    ET.SubElement(query, "unit").text = "f"
    return ET.tostring(request)


def fixed_city_forecast(read, *, origin, expected_origin, bridge, length,
                        transfer_encoding, provider):
    if not expected_origin or origin != expected_origin or bridge != "1":
        return 403, b""
    if length != "1" or transfer_encoding is not None:
        return 400, b""
    try:
        city = read(1)
    except TimeoutError:
        return 408, b""
    if city not in (b"1", b"2", b"3", b"4"):
        return 400, b""
    try:
        xml = respond(forecast_request(CITY_CHOICES[int(city) - 1]), provider=provider)
    except ForecastUnavailable:
        return 503, b""
    if not 0 < len(xml) <= MAX_XML_BYTES:
        return 503, b""
    return 200, xml


def response_headers(status, body):
    return [
        ("Content-Type", "text/xml; charset=utf-8" if status == 200 else "text/plain"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
    ]


class FixedCityWeatherHandler(BaseHTTPRequestHandler):
    def _headers(self, status, length, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _reply(self, status, body=b"", kind="text/plain"):
        self._headers(status, len(body), kind)
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_POST(self):
        if self.path != WEATHER_PATH:
            return self._reply(404)

        def single_header(name):
            values = self.headers.get_all(name, [])
            return values[0] if len(values) == 1 else None

        status, body = fixed_city_forecast(
            self.rfile.read, origin=single_header("Origin"), expected_origin=self._origin(),
            bridge=single_header("X-Weather-Bridge"), length=single_header("Content-Length"),
            transfer_encoding=self.headers.get("Transfer-Encoding"),
            provider=self.forecast_provider,
        )
        self.send_response(status)
        for name, value in response_headers(status, body):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)
