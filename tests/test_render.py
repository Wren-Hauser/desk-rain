import io
from dataclasses import replace

import pytest
from rich.console import Console

from desk_rain.cli.render import render_text
from desk_rain.cli.render_rich import build_rich_report
from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast

DENVER = make_location(39.74, -104.99, city="Denver", region="Colorado", country="US")


@pytest.fixture
def full_report(load_fixture) -> WeatherReport:
    query = ForecastQuery(Units.IMPERIAL, hourly_hours=12, daily_days=7)
    return WeatherReport(DENVER, parse_forecast(load_fixture("forecast_full_imperial.json"), query))


def test_plain_text_full_report(full_report) -> None:
    assert render_text(full_report).splitlines() == [
        "Denver, Colorado, US",
        "Partly cloudy · 41°F (feels like 36°F)",
        "Humidity 48% · Wind 9 mph NW · Precip 0.00 in",
        "Updated 2:15 PM MST",
        "",
        "Next 3 hours",
        "  Time  Temp  Precip   Wind  Conditions",
        "  2 PM  41°F      0%  9 mph  Partly cloudy",
        "  3 PM  40°F     10%  8 mph  Overcast",
        "  4 PM  36°F       -  4 mph  Slight rain",
        "",
        "Next 2 days",
        "  Day         High   Low  Precip  Sunrise   Sunset  Conditions",
        "  Today       48°F  22°F      0%  7:20 AM  4:43 PM  Partly cloudy",
        "  Tue Dec 29  33°F  18°F     65%  7:20 AM  4:43 PM  Slight snowfall",
    ]


def test_plain_text_metric_and_calm_wind(full_report) -> None:
    current = replace(full_report.forecast.current, units=Units.METRIC, wind_speed=0.3)
    report = replace(full_report, forecast=replace(full_report.forecast, current=current))

    lines = render_text(report).splitlines()

    assert lines[1] == "Partly cloudy · 41°C (feels like 36°C)"
    assert lines[2] == "Humidity 48% · Wind calm · Precip 0.0 mm"  # no direction when calm
    assert "  2 PM  41°C      0%  9 km/h  Partly cloudy" in lines


def test_rich_report_contains_the_same_information(full_report) -> None:
    buffer = io.StringIO()
    Console(file=buffer, width=100, color_system=None).print(build_rich_report(full_report))
    output = buffer.getvalue()

    for expected in (
        "Denver, Colorado, US",
        "41°F",
        "feels like 36°F",
        "Next 3 hours",
        "Slight rain",
        "Next 2 days",
        "Tue Dec 29",
        "65%",
        "Updated 2:15 PM MST",
    ):
        assert expected in output
