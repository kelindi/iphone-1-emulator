# Original Weather backend

This backend answers the original app's discovered XML protocol. The standalone harness defaults to deterministic fixtures; the opt-in local browser phone below serves live National Weather Service forecasts.

Run from the repository root using Python 3.9 or later:

```sh
python3 -m unittest discover -s tools/legacy_services -p 'test_*.py' -v
python3 -m tools.legacy_services.server --port 8180
```

The server listens only on loopback. In a second terminal:

```sh
curl -H 'Content-Type: text/xml' --data-binary @tools/legacy_services/fixtures/forecast-request.xml http://127.0.0.1:8180/dgw
```

`weather.respond(bytes)` is the transport-independent entry point. It accepts the original `getforecastbylocationid` and `getlocationid` request shapes for Cupertino and New York, emits attribute-based forecasts with six days, and emits text-based city-search results. Unknown identifiers/searches produce empty lists; unsupported requests fail. It does not forward requests to the historical Apple hostname, store device identifiers, or supply a guest TCP/IP interface.

Demo responses mark the fixed dataset in XML and HTTP metadata. **That metadata is not a user-visible demo label.** Before product integration, the surrounding phone controls must visibly identify demo service mode. Demo values are invented constants. Time fields use minutes since midnight, consistent with the original app's direct integer comparisons; this does not establish the old server's units.

The loopback HTTP harness bounds request size to16 KiB, city requests to16 entries and text fields to128 characters. It is an experimental fixture server, not a deployed public gateway. It has no provider credentials, accounts or persistence. Original protocol details and remaining acceptance are in [the source contract](https://github.com/kelindi/iphone-1/releases/tag/traces-archive) (`docs/traces/weather-service-contract/README.md` in the traces archive) and [service plan](../../plans/legacy-services.md).

Tests cover the demo and live-provider contracts, including HTTP delivery. They do **not** execute Apple's XML parser or prove native forecast display, unit conversion, city editing or persistence.

## Real data with no API key

```sh
python3 -m tools.legacy_services.server --provider nws --port 8180
curl -H 'Content-Type: text/xml' --data-binary @tools/legacy_services/fixtures/forecast-request.xml http://127.0.0.1:8180/dgw
```

This mode uses the free [NOAA National Weather Service API](https://www.weather.gov/documentation/services-web-api). It serves the current-hour **forecast**, not a station observation. It derives six calendar-day ranges from local hourly forecasts; today's range omits hours already past. Condition mappings and daylight bounds are approximate. The XML includes the source and current-hour validity time. The two default cities are supported by name or their configured ZIP (95014 and 10007); this is not a general ZIP lookup.

Only the configured coordinates reach the provider. Forecasts are cached for up to five minutes within their valid hour; a fetch failure returns HTTP 503, never sample data.

## Run the original Weather app locally

1. Build the own guest daemon with Clang 15, classic ARMv6-capable ld64, and the OS 1.0 libSystem extracted from your prepared image. The existing build audits all imports:

   ```sh
   python3 tools/legacy_services/guest_http/build.py --weather-live \
     --clang /path/to/clang-15 --ld64 /path/to/ld64 --libsystem /path/to/libSystem.B.dylib \
     --output .context/weather-live/arm
   ```

2. Use the [copy-only gateway installer](guest_http/WEATHER_GATEWAY.md#supplemental-resolver-candidate) with `--resolvers-sha256`, the newly built `iphone1-weather-http` and the bundled `com.iphone1.weather-http.plist`. This adds the own daemon, its launch entry, and only the Weather resolver route to a **new** image. A native boot snapshot made from that image also works; a stock phone or an old save without the daemon does not. Do not commit the disk, snapshot, or extracted library.
3. Build the browser runtime with `bash tools/build-web.sh` if it is not already built, then run:

   ```sh
   python3 -m tools.legacy_services.browser --guest-image /path/to/provisioned-phone.snap --port 8181
   ```

4. Open `http://127.0.0.1:8181/` in a fresh browser profile. A pristine starter snapshot from the rebuilt daemon sets the phone time once before the lock screen, via the original OS clock API. Saved phones and their dates are not reinitialized. For an older provisioned snapshot, set the guest date in **Settings → General → Date & Time → Set Automatically off → Set Date & Time** if needed. Unlock and open the original Weather app. Its weekday labels and “Updated” time still use the guest clock and timezone; NOAA’s daily ranges use each city's local date.

The daemon handles the native app's DNS/HTTP on guest loopback. Only a fixed city selector crosses the guest mailbox to the local browser worker, which calls the same-origin loopback server and receives bounded legacy XML. No URLs, XML requests, or device identifiers from the guest reach the host. This profile does not use the stock offline bundle or change the public phone or its default firmware manifest.

## Public rollout gate

The Vercel project serves the static shell and a Python function at `POST /api/weather`. The function accepts one byte (1 = Cupertino, 2 = New York, 3 = both, 4 = both in reverse order) and requires the same site origin and the Weather bridge header. It sends only the configured city coordinates to NOAA, not the caller's location, cookies, or IP. Failures return 503; the endpoint never substitutes demo data. The header/origin checks restrict browser access, not direct HTTP clients.

The site still [requires a published immutable Cloudflare runtime release](../../docs/cloudflare-assets.md). Uploading only the generated `assets/releases/<id>/` files is additive: it does not change the current pin, publish a snapshot or expose the site function. The checked-in manifest leaves live Weather off.

Activation is separate: approve the provisioned starter snapshot for publication on the existing firmware host, pin the snapshot parts by size and SHA-256, and set `liveWeather: true` in the site manifest. The manifest changes the content ID, so build and verify that exact release before updating the CDN pin and promoting the site. Verify free-tier headroom and the function on the approved host before promotion. Existing checkpoints take precedence over the starter and are never clock-seeded; old saves without the daemon retain their previous Weather behavior. Near midnight in different time zones (or if the guest's date is deliberately altered), the app can label a city's ranges a day off because it uses the guest date, not the city's date.

For a local two-origin check, build with the test CDN's loopback base and pass the output `site/` directory to the local Weather server with `--site-root`. That server rewrites the manifest only in the local test, uses the same request handler logic, and does not serve the stock offline cache.
