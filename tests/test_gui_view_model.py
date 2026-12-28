import pytest

from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui.scene import IDLE_SCENE, Precipitation
from desk_rain.gui.view_model import PLACEHOLDER, ViewState, to_view_model


@pytest.fixture
def report(load_fixture) -> WeatherReport:
    forecast = parse_forecast(
        load_fixture("forecast_full_imperial.json"), ForecastQuery(Units.IMPERIAL, 3, 2)
    )
    return WeatherReport(make_location(39.74, -104.99, city="Denver", country="US"), forecast)


def test_at_rest_the_card_is_glanceable(report) -> None:
    view_model = to_view_model(ViewState(report=report))

    assert view_model.temperature == "41°"
    assert view_model.condition == "Partly cloudy"
    assert view_model.location == "Denver, US"
    assert view_model.high_low == "H 48°  L 22°"
    assert view_model.feels_like == "Feels like 36°"
    assert view_model.updated == "Updated 2:15 PM MST"
    assert view_model.scene.precipitation is Precipitation.NONE
    assert (view_model.status, view_model.status_is_error, view_model.busy) == ("", False, False)


def test_details_list_hours_and_days(report) -> None:
    view_model = to_view_model(ViewState(report=report))

    assert view_model.details == "Humidity 48% · Wind 9 mph NW"
    assert [hour.label for hour in view_model.hourly] == ["Now", "3 PM", "4 PM"]
    assert view_model.hourly[1].temperature_text == "40°"  # 39.6 rounded
    assert [(day.label, day.high, day.low) for day in view_model.daily] == [
        ("Today", "48°", "22°"),
        ("Tue", "33°", "18°"),
    ]
    assert view_model.daily[0].icon_name.endswith("-day")  # day columns use daytime icons


def test_tray_and_screen_reader_text(report) -> None:
    view_model = to_view_model(ViewState(report=report))
    assert view_model.tray_text == "41°"
    assert view_model.summary == "41°F Partly cloudy, Denver, US"


def test_nothing_loaded_yet() -> None:
    view_model = to_view_model(ViewState(busy=True))

    assert (view_model.temperature, view_model.tray_text) == (PLACEHOLDER, PLACEHOLDER)
    assert view_model.scene == IDLE_SCENE
    assert (view_model.status, view_model.busy) == ("Waiting for weather…", True)


@pytest.mark.parametrize(
    ("has_report", "expected_status"),
    [(True, "Offline. Showing the last update."), (False, "Offline.")],
)
def test_errors_keep_the_last_report_visible(report, has_report, expected_status) -> None:
    view_model = to_view_model(ViewState(report=report if has_report else None, error="Offline."))

    assert (view_model.status, view_model.status_is_error) == (expected_status, True)
    assert (view_model.temperature != PLACEHOLDER) is has_report


def test_missing_daily_section_leaves_high_low_out(load_fixture) -> None:
    forecast = parse_forecast(
        load_fixture("forecast_current_imperial.json"), ForecastQuery(Units.IMPERIAL)
    )
    view_model = to_view_model(ViewState(report=WeatherReport(make_location(1, 2), forecast)))
    assert (view_model.high_low, view_model.hourly, view_model.daily) == ("", (), ())


def test_card_hours_start_now_when_whole_days_are_fetched(load_fixture) -> None:
    forecast = parse_forecast(
        load_fixture("forecast_detail_imperial.json"),
        ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2),
    )
    view_model = to_view_model(ViewState(report=WeatherReport(make_location(1, 2), forecast)))

    # Observed at 2:15 PM: the 2 PM hour is "Now", and the hours before it are left out.
    assert [hour.label for hour in view_model.hourly[:3]] == ["Now", "3 PM", "4 PM"]
    assert len(view_model.hourly) == 12
