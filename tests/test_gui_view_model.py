from dataclasses import replace

import pytest

from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui.icons import UNKNOWN_ICON
from desk_rain.gui.view_model import PLACEHOLDER, ViewState, to_view_model


@pytest.fixture
def report(load_fixture) -> WeatherReport:
    forecast = parse_forecast(
        load_fixture("forecast_current_imperial.json"), ForecastQuery(Units.IMPERIAL)
    )
    return WeatherReport(make_location(39.74, -104.99, city="Denver", country="US"), forecast)


def test_report_is_formatted_for_display(report) -> None:
    view_model = to_view_model(ViewState(report=report))

    assert view_model.icon_name == "partly-cloudy-day"
    assert view_model.temperature == "41°F"
    assert view_model.condition == "Partly cloudy"
    assert view_model.feels_like == "Feels like 36°F"
    assert view_model.location == "Denver, US"
    assert view_model.details == "Humidity 48% · Wind 9 mph NW · Precip 0.00 in"
    assert view_model.updated == "Updated 2:15 PM MST"
    assert (view_model.status, view_model.status_is_error, view_model.busy) == ("", False, False)


def test_night_uses_night_icon(report) -> None:
    night = replace(report.forecast.current, is_day=False)
    state = ViewState(report=replace(report, forecast=replace(report.forecast, current=night)))
    assert to_view_model(state).icon_name == "partly-cloudy-night"


def test_nothing_loaded_yet() -> None:
    view_model = to_view_model(ViewState(busy=True))

    assert (view_model.icon_name, view_model.temperature) == (UNKNOWN_ICON, PLACEHOLDER)
    assert (view_model.status, view_model.busy) == ("Updating…", True)


@pytest.mark.parametrize(
    ("has_report", "expected_status"),
    [(True, "Offline. Showing the last update."), (False, "Offline.")],
)
def test_errors_keep_the_last_report_visible(report, has_report, expected_status) -> None:
    view_model = to_view_model(ViewState(report=report if has_report else None, error="Offline."))

    assert (view_model.status, view_model.status_is_error) == (expected_status, True)
    assert (view_model.temperature != PLACEHOLDER) is has_report


@pytest.mark.parametrize(
    ("searched", "busy", "expected"), [(None, False, False), ("x", False, True), ("x", True, False)]
)
def test_my_location_button_only_after_a_search(searched, busy, expected) -> None:
    location = make_location(1, 2) if searched else None
    state = ViewState(searched_location=location, busy=busy)
    assert to_view_model(state).can_return_to_my_location is expected
