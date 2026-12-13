"""Serve an isolated browser phone with a live-Weather guest image on loopback."""
import argparse
import hashlib
import json
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import shutil
from xml.etree import ElementTree as ET

from .nws import NWS
from .weather import CITIES, ForecastUnavailable, respond

WEB_ROOT = Path(__file__).resolve().parents[2] / "web"
CITY_CHOICES = (CITIES[:1], CITIES[1:], CITIES, CITIES[::-1])


def forecast_request(selected):
    request = ET.Element("request", api="weather", apiver="1.0.0")
    query = ET.SubElement(request, "query", type="getforecastbylocationid", id="30")
    cities = ET.SubElement(query, "list")
    for city in selected:
        ET.SubElement(cities, "id").text = city.identifier
    ET.SubElement(query, "language").text = "en"
    ET.SubElement(query, "unit").text = "f"
    return ET.tostring(request)


class BrowserWeatherServer(HTTPServer):
    def __init__(self, port, guest_image, provider):
        self.guest_image = guest_image.resolve(strict=True)
        digest = hashlib.sha256()
        with self.guest_image.open("rb") as image:
            for chunk in iter(lambda: image.read(1024 * 1024), b""):
                digest.update(chunk)
        pin = digest.hexdigest()
        is_snapshot = self.guest_image.name.endswith((".snap", ".snap.gz"))
        suffix = ".gz" if self.guest_image.name.endswith(".gz") else ""
        self.asset = f"local-weather-phone-{pin}{suffix}"
        manifest = json.loads((WEB_ROOT / "manifest.json").read_text())
        manifest.pop("snapshot", None)
        manifest["snapshot" if is_snapshot else "rootfs"] = self.asset
        manifest["liveWeather"] = True
        manifest["assetSha256"][self.asset] = pin
        manifest["assetBytes"][self.asset] = self.guest_image.stat().st_size
        self.manifest = json.dumps(manifest).encode("utf-8")
        self.forecast_provider = provider
        super().__init__(("127.0.0.1", port), BrowserHandler)


class BrowserHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=str(WEB_ROOT))

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, format, *args):
        pass

    def _origin(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def _local_host(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def list_directory(self, path):
        self.send_error(404)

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

    def _serve(self, method):
        if not self._local_host():
            return self._reply(403)
        if self.path == "/manifest.json":
            return self._reply(200, self.server.manifest, "application/json")
        if self.path == "/" + self.server.asset:
            with self.server.guest_image.open("rb") as image:
                self._headers(200, self.server.guest_image.stat().st_size, "application/octet-stream")
                if self.command == "GET":
                    shutil.copyfileobj(image, self.wfile)
            return
        if self.path == "/service-worker.js":
            return self._reply(404)  # The stock offline bundle does not pin this disposable phone.
        return method()

    def do_GET(self):
        self._serve(super().do_GET)

    def do_HEAD(self):
        self._serve(super().do_HEAD)

    def do_POST(self):
        if self.path != "/local-weather":
            return self._reply(404)
        if (not self._local_host() or self.headers.get_all("Origin") != [self._origin()] or
                self.headers.get_all("X-Weather-Bridge") != ["1"]):
            return self._reply(403)
        if self.headers.get_all("Content-Length") != ["1"] or "Transfer-Encoding" in self.headers:
            return self._reply(400)
        try:
            city = self.rfile.read(1)
        except TimeoutError:
            return self._reply(408)
        if city not in (b"1", b"2", b"3", b"4"):
            return self._reply(400)
        try:
            xml = respond(forecast_request(CITY_CHOICES[int(city) - 1]),
                          provider=self.server.forecast_provider)
        except ForecastUnavailable:
            return self._reply(503)
        if len(xml) > 4064:
            return self._reply(503)
        return self._reply(200, xml, "text/xml; charset=utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest-image", required=True, type=Path, help="Locally provisioned disk or snapshot")
    parser.add_argument("--port", default=8181, type=int)
    args = parser.parse_args()
    with BrowserWeatherServer(args.port, args.guest_image, NWS()) as server:
        print(f"Local live Weather phone: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
