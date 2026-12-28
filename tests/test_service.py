"""Composition tests: no HTTP at all, just plain functions passed in."""

from datetime import UTC, datetime

from desk_rain.core.models import CurrentWeather, Location, Units, make_location
from desk_rain.core.service import get_current_report

LONDON = make_location(51.5, -0.12, city="London")


def _fake_weather(location: Location, units: Units) -> CurrentWeather:
    return CurrentWeather(
        observed_at=datetime(2026, 12, 28, 18, 30, tzinfo=UTC),
        temperature=50.0,
        apparent_temperature=43.0,
        relative_humidity=64,
        precipitation=0.0,
        weather_code=3,
        wind_speed=8.0,
        wind_direction_degrees=270,
        is_day=False,
        units=units,
    )


def test_report_combines_location_and_weather() -> None:
    report = get_current_report(lambda: LONDON, _fake_weather, Units.METRIC)

    assert report.location is LONDON
    assert report.current.units is Units.METRIC


def test_weather_is_fetched_for_the_located_place() -> None:
    requested: list[tuple[Location, Units]] = []

    def recording_fetcher(location: Location, units: Units) -> CurrentWeather:
        requested.append((location, units))
        return _fake_weather(location, units)

    get_current_report(lambda: LONDON, recording_fetcher, Units.IMPERIAL)

    assert requested == [(LONDON, Units.IMPERIAL)]
