"""Serve an isolated browser phone with a live-Weather guest image on loopback."""
import argparse
import hashlib
import json
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import shutil

from web.weather_backend.nws import NWS
from web.weather_backend.relay import FixedCityWeatherHandler

WEB_ROOT = Path(__file__).resolve().parents[2] / "web"


class BrowserWeatherServer(HTTPServer):
    def __init__(self, port, guest_image, provider, site_root=WEB_ROOT):
        self.site_root = site_root.resolve(strict=True)
        self.guest_image = guest_image.resolve(strict=True)
        digest = hashlib.sha256()
        with self.guest_image.open("rb") as image:
            for chunk in iter(lambda: image.read(1024 * 1024), b""):
                digest.update(chunk)
        pin = digest.hexdigest()
        is_snapshot = self.guest_image.name.endswith((".snap", ".snap.gz"))
        suffix = ".gz" if self.guest_image.name.endswith(".gz") else ""
        self.asset = f"local-weather-phone-{pin}{suffix}"
        manifest = json.loads((self.site_root / "manifest.json").read_text())
        manifest.pop("snapshot", None)
        manifest["snapshot" if is_snapshot else "rootfs"] = self.asset
        manifest["liveWeather"] = True
        manifest["assetSha256"][self.asset] = pin
        manifest["assetBytes"][self.asset] = self.guest_image.stat().st_size
        self.manifest = json.dumps(manifest).encode("utf-8")
        self.forecast_provider = provider
        super().__init__(("127.0.0.1", port), BrowserHandler)


class BrowserHandler(FixedCityWeatherHandler, SimpleHTTPRequestHandler):
    def __init__(self, request, client_address, server):
        self.forecast_provider = server.forecast_provider
        super().__init__(request, client_address, server, directory=str(server.site_root))

    def log_message(self, format, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def _origin(self):
        if self._local_host():
            return f"http://127.0.0.1:{self.server.server_port}"

    def _local_host(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def list_directory(self, path):
        self.send_error(404)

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest-image", required=True, type=Path, help="Locally provisioned disk or snapshot")
    parser.add_argument("--port", default=8181, type=int)
    parser.add_argument("--site-root", default=WEB_ROOT, type=Path, help="Optional split build site directory")
    args = parser.parse_args()
    with BrowserWeatherServer(args.port, args.guest_image, NWS(), args.site_root) as server:
        print(f"Local live Weather phone: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
