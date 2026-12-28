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


WHOLE_DAYS = ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2)


def test_whole_days_ask_for_days_not_hours() -> None:
    params = build_forecast_params(DENVER, WHOLE_DAYS)

    assert "forecast_hours" not in params  # that would count from now, not from midnight
    assert params["forecast_days"] == 2
    assert params["hourly"] == ",".join(HOURLY_VARIABLES)


def test_hours_and_whole_days_cannot_be_combined() -> None:
    with pytest.raises(ValueError, match="not both"):
        build_forecast_params(DENVER, ForecastQuery(Units.IMPERIAL, hourly_hours=3, hourly_days=1))


def test_hourly_days_are_trimmed_to_what_was_asked(load_fixture) -> None:
    query = ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=1)
    hourly = parse_forecast(load_fixture("forecast_detail_imperial.json"), query).hourly

    assert len(hourly) == 24
    assert hourly[0].time == datetime(2026, 12, 28, 0, 0, tzinfo=MST)


def test_parses_the_extra_detail(load_fixture) -> None:
    forecast = parse_forecast(load_fixture("forecast_detail_imperial.json"), WHOLE_DAYS)
    current, snowy_hour, snowy_day = forecast.current, forecast.hourly[24 + 14], forecast.daily[1]

    assert (current.pressure, current.dew_point, current.cloud_cover) == (1018.9, 22.4, 40)
    assert (current.wind_gusts, current.uv_index, current.visibility) == (17.4, 2.1, 79200.0)
    assert (snowy_hour.precipitation, snowy_hour.weather_code, snowy_hour.cloud_cover) == (
        0.08,
        73,
        95,
    )
    assert snowy_hour.pressure is not None and snowy_hour.wind_direction_degrees == 20
    assert (snowy_day.precipitation_sum, snowy_day.snowfall_sum) == (0.52, 5.2)
    assert (snowy_day.wind_gusts_max, snowy_day.uv_index_max) == (30.9, 1.2)
    assert snowy_day.daylight == timedelta(seconds=33784.0)


def test_showers_count_as_rain(load_fixture) -> None:
    payload = load_fixture("forecast_detail_imperial.json")
    payload["daily"]["rain_sum"] = [0.1, 0.0]
    payload["daily"]["showers_sum"] = [0.05, 0.0]

    assert parse_forecast(payload, WHOLE_DAYS).daily[0].rain_sum == pytest.approx(0.15)


def test_responses_without_the_extra_detail_still_parse(load_fixture) -> None:
    # e.g. a response cached before the extra variables were requested.
    forecast = parse_forecast(load_fixture("forecast_full_imperial.json"), FULL)

    assert forecast.current.pressure is None
    assert forecast.hourly[0].uv_index is None
    assert forecast.daily[0].precipitation_sum is None


def _truncated_hourly_column(payload: dict) -> dict:
    payload["hourly"]["temperature_2m"].pop()
    return payload


def _truncated_extra_column(payload: dict) -> dict:
    payload["hourly"]["uv_index"].pop()
    return payload


@pytest.mark.parametrize(
    ("fixture", "query", "corrupt"),
    [
        ("forecast_current_imperial.json", CURRENT_ONLY, lambda p: {}),
        ("forecast_current_imperial.json", CURRENT_ONLY, lambda p: {"current": None}),
        ("forecast_current_imperial.json", FULL, lambda p: p),  # requested sections missing
        ("forecast_full_imperial.json", FULL, _truncated_hourly_column),
        ("forecast_detail_imperial.json", WHOLE_DAYS, _truncated_extra_column),
    ],
    ids=["empty", "null-current", "missing-sections", "ragged-columns", "ragged-extra"],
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
