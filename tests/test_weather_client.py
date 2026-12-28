from datetime import datetime, timedelta, timezone

import httpx
import pytest

from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.models import Units, make_location
from desk_rain.core.weather_client import (
    CURRENT_VARIABLES,
    FORECAST_URL,
    build_forecast_params,
    fetch_current_weather,
    parse_current_weather,
)

DENVER = make_location(39.7392, -104.9903, city="Denver")

# --- Pure: request building -----------------------------------------------------------------


def test_imperial_params_include_unit_overrides() -> None:
    params = build_forecast_params(DENVER, Units.IMPERIAL)

    assert params["latitude"] == 39.7392
    assert params["longitude"] == -104.9903
    assert params["current"].split(",") == list(CURRENT_VARIABLES)
    assert params["timezone"] == "auto"
    assert params["temperature_unit"] == "fahrenheit"
    assert params["wind_speed_unit"] == "mph"
    assert params["precipitation_unit"] == "inch"


def test_metric_params_rely_on_api_defaults() -> None:
    params = build_forecast_params(DENVER, Units.METRIC)

    for unit_param in ("temperature_unit", "wind_speed_unit", "precipitation_unit"):
        assert unit_param not in params


# --- Pure: response parsing -----------------------------------------------------------------


def test_parses_current_weather(load_fixture) -> None:
    weather = parse_current_weather(load_fixture("forecast_current_imperial.json"), Units.IMPERIAL)

    assert weather.temperature == 41.3
    assert weather.apparent_temperature == 35.8
    assert weather.relative_humidity == 48
    assert weather.precipitation == 0.0
    assert weather.weather_code == 2
    assert weather.wind_speed == 9.2
    assert weather.wind_direction_degrees == 315
    assert weather.is_day is True
    assert weather.units is Units.IMPERIAL


def test_observed_time_carries_local_offset_and_zone_name(load_fixture) -> None:
    payload = load_fixture("forecast_current_imperial.json")

    observed_at = parse_current_weather(payload, Units.IMPERIAL).observed_at

    assert observed_at == datetime(2026, 12, 28, 14, 15, tzinfo=timezone(timedelta(hours=-7)))
    assert observed_at.tzname() == "MST"


@pytest.mark.parametrize(
    "payload",
    [{}, {"current": {"time": "2026-12-28T14:15"}}, {"current": None}],
)
def test_malformed_payload_is_reported(payload) -> None:
    with pytest.raises(ServiceUnavailableError, match="unexpected response"):
        parse_current_weather(payload, Units.IMPERIAL)


# --- I/O ------------------------------------------------------------------------------------


def test_fetch_sends_built_params(mock_api, http_client, load_fixture) -> None:
    route = mock_api.get(FORECAST_URL).respond(json=load_fixture("forecast_current_imperial.json"))

    weather = fetch_current_weather(http_client, DENVER, Units.IMPERIAL)

    assert weather.temperature == 41.3
    sent = route.calls.last.request.url.params
    assert sent["temperature_unit"] == "fahrenheit"
    assert sent["latitude"] == "39.7392"


def test_api_error_reason_is_surfaced(mock_api, http_client) -> None:
    mock_api.get(FORECAST_URL).respond(
        status_code=400, json={"error": True, "reason": "Latitude must be in range of -90 to 90°."}
    )

    with pytest.raises(ServiceUnavailableError, match=r"HTTP 400: Latitude must be in range"):
        fetch_current_weather(http_client, DENVER, Units.IMPERIAL)


def test_timeout_is_reported(mock_api, http_client) -> None:
    mock_api.get(FORECAST_URL).mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(ServiceUnavailableError, match="did not respond in time"):
        fetch_current_weather(http_client, DENVER, Units.IMPERIAL)


def test_non_json_body_is_reported(mock_api, http_client) -> None:
    mock_api.get(FORECAST_URL).respond(text="<html>oops</html>")

    with pytest.raises(ServiceUnavailableError, match="not JSON"):
        fetch_current_weather(http_client, DENVER, Units.IMPERIAL)
