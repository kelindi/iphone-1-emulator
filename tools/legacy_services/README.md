# Original Weather backend

This standalone backend answers the original app's discovered XML protocol. **The browser phone is not connected to it yet.** It uses deterministic fixtures by default and can opt in to live National Weather Service forecasts.

Run from the repository root using Python 3.9 or later:

```sh
python3 -m unittest discover -s tools/legacy_services -p 'test_*.py' -v
python3 -m tools.legacy_services.server --port 8180
```

The server listens only on loopback. In a second terminal:

```sh
curl -H 'Content-Type: text/xml' --data-binary @tools/legacy_services/fixtures/forecast-request.xml http://127.0.0.1:8180/dgw
```

`weather.respond(bytes)` is the transport-independent entry point for a future gateway. It accepts the original `getforecastbylocationid` and `getlocationid` request shapes for Cupertino and New York, emits attribute-based forecasts with six days, and emits text-based city-search results. Unknown identifiers/searches produce empty lists; unsupported requests fail. It does not forward requests to the historical Apple hostname, store device identifiers, or supply a guest TCP/IP interface.

Demo responses mark the fixed dataset in XML and HTTP metadata. **That metadata is not a user-visible demo label.** Before product integration, the surrounding phone controls must visibly identify demo service mode. Demo values are invented constants. Time fields use minutes since midnight, consistent with the original app's direct integer comparisons; this does not establish the old server's units.

The loopback HTTP harness bounds request size to16 KiB, city requests to16 entries and text fields to128 characters. It is an experimental fixture server, not a deployed public gateway. It has no provider credentials, accounts or persistence. Original protocol details and remaining acceptance are in [the source contract](https://github.com/kelindi/iphone-1/releases/tag/traces-archive) (`docs/traces/weather-service-contract/README.md` in the traces archive) and [service plan](../../plans/legacy-services.md).

Tests cover the demo and live-provider contracts, including HTTP delivery. They do **not** execute Apple's XML parser or prove native forecast display, unit conversion, city editing or persistence.

## Real data with no API key

```sh
python3 -m tools.legacy_services.server --provider nws --port 8180
curl -H 'Content-Type: text/xml' --data-binary @tools/legacy_services/fixtures/forecast-request.xml http://127.0.0.1:8180/dgw
```

This mode uses the free [NOAA National Weather Service API](https://www.weather.gov/documentation/services-web-api). It serves the current-hour **forecast**, not a station observation. It derives six calendar-day ranges from local hourly forecasts; today's range omits hours already past. Condition mappings and daylight bounds are approximate. The XML includes the source and current-hour validity time. The two default cities are supported by name or their configured ZIP (95014 and 10007); this is not a general ZIP lookup.

Only the configured coordinates reach the provider. Forecasts are cached for up to five minutes within their valid hour; a fetch failure returns HTTP 503, never sample data. A browser rollout still needs a guest-to-host transport for the original app's DNS/HTTP traffic and visible attribution for the NWS data.
