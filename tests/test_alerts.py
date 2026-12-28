from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from desk_rain.core.alerts import weather_alerts
from desk_rain.core.models import (
    CurrentWeather,
    Forecast,
    HourlyForecast,
    Units,
    WeatherReport,
    make_location,
)

NOW = datetime(2026, 12, 28, 14, 15, tzinfo=timezone(timedelta(hours=-7)))
DENVER = make_location(39.74, -104.99, city="Denver", country="US")
DRY_NOW = CurrentWeather(NOW, 41.0, 36.0, 48, 0.0, 2, 9.0, 315, True, Units.IMPERIAL)


def hour(offset_hours: int, code: int = 2, chance: int | None = 0, wind: float = 5.0):
    start = NOW.replace(minute=0) + timedelta(hours=offset_hours)
    return HourlyForecast(start, 40.0, chance, code, wind)


def report(current=DRY_NOW, hourly=()) -> WeatherReport:
    return WeatherReport(DENVER, Forecast(current, tuple(hourly)))


def test_nothing_to_say_on_a_quiet_day() -> None:
    assert weather_alerts(report(hourly=[hour(0), hour(1), hour(2)])) == ()


def test_rain_within_the_hour() -> None:
    (alert,) = weather_alerts(report(hourly=[hour(0), hour(1, code=61, chance=80)]))

    assert alert.title == "Rain soon"
    assert alert.message == "Rain likely in Denver, US around 3 PM (80% chance)."


@pytest.mark.parametrize(
    ("upcoming", "expected_title"),
    [
        (hour(1, code=2, chance=75), "Rain soon"),  # a high chance is enough
        (hour(1, code=73, chance=None), "Snow soon"),
        (hour(1, code=2, chance=40), None),
        (hour(2, code=61, chance=90), None),  # more than an hour away
    ],
)
def test_rain_soon_threshold_and_window(upcoming, expected_title) -> None:
    titles = [alert.title for alert in weather_alerts(report(hourly=[hour(0), upcoming]))]
    assert titles == ([expected_title] if expected_title else [])


def test_no_rain_soon_alert_while_already_raining() -> None:
    raining = replace(DRY_NOW, weather_code=63)
    assert weather_alerts(report(raining, [hour(1, code=63, chance=100)])) == ()


@pytest.mark.parametrize(
    ("current", "hourly", "message"),
    [
        (replace(DRY_NOW, weather_code=95), [], "Thunderstorm in Denver, US now."),
        (DRY_NOW, [hour(3, code=82)], "Violent rain showers in Denver, US around 5 PM."),
        (replace(DRY_NOW, wind_speed=45), [], "Strong wind (45 mph) in Denver, US now."),
    ],
)
def test_severe_weather(current, hourly, message) -> None:
    alerts = [a for a in weather_alerts(report(current, hourly)) if a.title == "Severe weather"]
    assert [a.message for a in alerts] == [message]


def test_keys_identify_the_event_not_the_fetch() -> None:
    """Fetching again shouldn't produce a "new" alert for the same rain shower or storm."""
    first = weather_alerts(report(replace(DRY_NOW, weather_code=95), [hour(1, code=61)]))
    later = replace(DRY_NOW, observed_at=NOW + timedelta(minutes=10), weather_code=95)
    again = weather_alerts(report(later, [hour(1, code=61)]))
    assert {a.key for a in first} == {a.key for a in again}
