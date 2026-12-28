from datetime import datetime, timedelta, timezone

import pytest

from desk_rain.core.air_quality import (
    AIR_QUALITY_URL,
    AIR_QUALITY_VARIABLES,
    MAX_FORECAST_DAYS,
    build_air_quality_params,
    fetch_air_quality,
    parse_air_quality,
)
from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.models import make_location

DENVER = make_location(39.7392, -104.9903, city="Denver")
MST = timezone(timedelta(hours=-7), "MST")


@pytest.mark.parametrize(("days", "sent"), [(1, 1), (7, 7), (16, MAX_FORECAST_DAYS), (0, 1)])
def test_params_ask_for_current_and_hourly(days: int, sent: int) -> None:
    params = build_air_quality_params(DENVER, days)

    assert params["current"] == params["hourly"] == ",".join(AIR_QUALITY_VARIABLES)
    assert (params["timezone"], params["forecast_days"]) == ("auto", sent)


def test_parses_current_and_hourly(load_fixture) -> None:
    air = parse_air_quality(load_fixture("air_quality_denver.json"))

    assert air.current.time == datetime(2026, 12, 28, 14, 0, tzinfo=MST)
    assert (air.current.us_aqi, air.current.european_aqi, air.current.pm2_5) == (54, 31, 7.4)
    assert len(air.hourly) == 48
    assert air.hourly[0].us_aqi == 40
    # The models stop part way through day two: those hours are all None.
    assert air.hourly[-1].us_aqi is None and air.hourly[-1].ozone is None


def test_missing_current_section_is_tolerated(load_fixture) -> None:
    payload = load_fixture("air_quality_denver.json")
    del payload["current"]
    assert parse_air_quality(payload).current is None


def test_malformed_payload_is_reported(load_fixture) -> None:
    payload = load_fixture("air_quality_denver.json")
    payload["hourly"]["us_aqi"].pop()
    with pytest.raises(ServiceUnavailableError, match="air quality"):
        parse_air_quality(payload)


def test_fetch_sends_built_params(mock_api, fetch_json, load_fixture) -> None:
    route = mock_api.get(AIR_QUALITY_URL).respond(json=load_fixture("air_quality_denver.json"))

    assert fetch_air_quality(fetch_json, DENVER, 5).current.us_aqi == 54
    assert route.calls.last.request.url.params["forecast_days"] == "5"
