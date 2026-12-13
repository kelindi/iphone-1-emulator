"""Same-origin Weather function for the Vercel static site."""

from http import HTTPStatus

from weather_backend.relay import LIVE_PROVIDER, fixed_city_forecast, response_headers

PUBLIC_ORIGINS = {
    "2007.mobile": "https://2007.mobile",
    "www.2007.mobile": "https://www.2007.mobile",
}


def app(environ, start_response):
    if environ.get("REQUEST_METHOD") != "POST":
        status, body = 405, b""
    elif environ.get("QUERY_STRING"):
        status, body = 400, b""
    else:
        status, body = fixed_city_forecast(
            environ["wsgi.input"].read,
            origin=environ.get("HTTP_ORIGIN"),
            expected_origin=PUBLIC_ORIGINS.get(environ.get("HTTP_HOST")),
            bridge=environ.get("HTTP_X_WEATHER_BRIDGE"),
            length=environ.get("CONTENT_LENGTH"),
            transfer_encoding=environ.get("HTTP_TRANSFER_ENCODING"),
            provider=LIVE_PROVIDER,
        )
    headers = response_headers(status, body)
    if status == 405:
        headers.append(("Allow", "POST"))
    start_response(f"{status} {HTTPStatus(status).phrase}", headers)
    return [body]
