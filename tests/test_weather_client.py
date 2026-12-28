from datetime import date, datetime, timedelta, timezone

import pytest

from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.models import ForecastQuery, Units, make_location
from desk_rain.core.weather_client import (
    CURRENT_VARIABLES,
    DAILY_VARIABLES,
    FORECAST_URL,
    HOURLY_VARIABLES,
    build_forecast_params,
    fetch_forecast,
    parse_forecast,
)

DENVER = make_location(39.7392, -104.9903, city="Denver")
MST = timezone(timedelta(hours=-7))
CURRENT_ONLY = ForecastQuery(Units.IMPERIAL)
FULL = ForecastQuery(Units.IMPERIAL, hourly_hours=12, daily_days=7)

# --- Pure: request building -----------------------------------------------------------------


def test_current_only_imperial_params() -> None:
    assert build_forecast_params(DENVER, CURRENT_ONLY) == {
        "latitude": 39.7392,
        "longitude": -104.9903,
        "current": ",".join(CURRENT_VARIABLES),
        "timezone": "auto",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
    }


def test_metric_relies_on_api_defaults_and_sections_are_opt_in() -> None:
    params = build_forecast_params(DENVER, ForecastQuery(Units.METRIC, 12, 7))

    assert "temperature_unit" not in params
    assert params["hourly"] == ",".join(HOURLY_VARIABLES)
    assert params["daily"] == ",".join(DAILY_VARIABLES)
    assert (params["forecast_hours"], params["forecast_days"]) == (12, 7)


# --- Pure: response parsing -----------------------------------------------------------------


def test_parses_current_weather(load_fixture) -> None:
    forecast = parse_forecast(load_fixture("forecast_current_imperial.json"), CURRENT_ONLY)
    current = forecast.current

    assert current.observed_at == datetime(2026, 12, 28, 14, 15, tzinfo=MST)
    assert current.observed_at.tzname() == "MST"
    assert (current.temperature, current.apparent_temperature) == (41.3, 35.8)
    assert (current.relative_humidity, current.precipitation, current.weather_code) == (48, 0, 2)
    assert (current.wind_speed, current.wind_direction_degrees) == (9.2, 315)
    assert current.is_day is True
    assert current.units is Units.IMPERIAL
    assert (forecast.hourly, forecast.daily) == ((), ())


def test_parses_hourly(load_fixture) -> None:
    hourly = parse_forecast(load_fixture("forecast_full_imperial.json"), FULL).hourly

    assert len(hourly) == 3
    assert hourly[0].time == datetime(2026, 12, 28, 14, 0, tzinfo=MST)
    assert (hourly[1].temperature, hourly[1].precipitation_probability) == (39.6, 10)
    assert (hourly[2].weather_code, hourly[2].wind_speed) == (61, 4.1)
    assert hourly[2].precipitation_probability is None  # null in the response


def test_parses_daily(load_fixture) -> None:
    daily = parse_forecast(load_fixture("forecast_full_imperial.json"), FULL).daily

    assert [day.day for day in daily] == [date(2026, 12, 28), date(2026, 12, 29)]
    assert (daily[1].temperature_max, daily[1].temperature_min) == (33.1, 18.4)
    assert (daily[1].precipitation_probability_max, daily[1].weather_code) == (65, 71)
    assert daily[0].sunrise == datetime(2026, 12, 28, 7, 20, tzinfo=MST)
    assert daily[0].sunset == datetime(2026, 12, 28, 16, 43, tzinfo=MST)


def test_polar_night_has_no_sunrise_or_sunset(load_fixture) -> None:
    payload = load_fixture("forecast_full_imperial.json")
    # Observed from the live API at Svalbard in December: sunrise == sunset == midnight.
    payload["daily"]["sunrise"][0] = payload["daily"]["sunset"][0] = "2026-12-28T00:00"

    day = parse_forecast(payload, FULL).daily[0]

    assert (day.sunrise, day.sunset) == (None, None)


def _truncated_hourly_column(payload: dict) -> dict:
    payload["hourly"]["temperature_2m"].pop()
    return payload


@pytest.mark.parametrize(
    ("fixture", "query", "corrupt"),
    [
        ("forecast_current_imperial.json", CURRENT_ONLY, lambda p: {}),
        ("forecast_current_imperial.json", CURRENT_ONLY, lambda p: {"current": None}),
        ("forecast_current_imperial.json", FULL, lambda p: p),  # requested sections missing
        ("forecast_full_imperial.json", FULL, _truncated_hourly_column),
    ],
    ids=["empty", "null-current", "missing-sections", "ragged-columns"],
)
def test_malformed_payload_is_reported(load_fixture, fixture, query, corrupt) -> None:
    with pytest.raises(ServiceUnavailableError, match="unexpected response"):
        parse_forecast(corrupt(load_fixture(fixture)), query)


# --- I/O ------------------------------------------------------------------------------------


def test_fetch_sends_built_params(mock_api, fetch_json, load_fixture) -> None:
    route = mock_api.get(FORECAST_URL).respond(json=load_fixture("forecast_full_imperial.json"))

    assert fetch_forecast(fetch_json, DENVER, FULL).current.temperature == 41.3

    sent = route.calls.last.request.url.params
    assert (sent["latitude"], sent["forecast_hours"]) == ("39.7392", "12")
