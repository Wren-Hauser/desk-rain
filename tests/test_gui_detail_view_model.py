from dataclasses import replace
from datetime import date

import pytest

from desk_rain.core.air_quality import parse_air_quality
from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui.detail_view_model import (
    NO_VALUE,
    TILE_BUILDERS,
    day_data,
    pressure_trend,
    selected_index,
    to_detail_view_model,
)
from desk_rain.gui.scene import IDLE_SCENE, DayPhase, Precipitation
from desk_rain.gui.view_model import ViewState

DENVER = make_location(39.74, -104.99, city="Denver", country="US")
TODAY, TOMORROW = date(2026, 12, 28), date(2026, 12, 29)


@pytest.fixture
def report(load_fixture) -> WeatherReport:
    forecast = parse_forecast(
        load_fixture("forecast_detail_imperial.json"),
        ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2),
    )
    air = parse_air_quality(load_fixture("air_quality_denver.json"))
    return WeatherReport(DENVER, forecast, air)


def _tiles(view_model) -> dict:
    return {tile.title: tile for tile in view_model.tiles}


def test_today_shows_the_current_conditions(report) -> None:
    vm = to_detail_view_model(ViewState(report=report), None)

    assert vm.window_title == "desk-rain · Denver, US"
    assert (vm.temperature, vm.condition) == ("41°", "Partly cloudy")
    assert (vm.when, vm.updated) == ("Now", "Updated 2:15 PM MST")
    assert vm.summary == "Feels like 36°  ·  H 44°  L 24°"
    assert [(day.label, day.high, day.low, day.precipitation) for day in vm.days] == [
        ("Today", "44°", "24°", ""),  # no chance at all: nothing shown
        ("Tue 29", "36°", "16°", "80%"),
    ]
    assert vm.selected_day == 0


def test_today_tiles_use_current_values(report) -> None:
    tiles = _tiles(to_detail_view_model(ViewState(report=report), TODAY))

    assert tiles["Feels like"].value == "36°"
    assert tiles["Wind"].value == "9 mph NW"
    assert tiles["Wind"].caption == "Gusts 17 mph · up to 12 mph today"
    assert (tiles["Humidity"].value, tiles["Humidity"].caption) == ("48%", "Dew point 22°")
    assert tiles["Pressure"].value == "30.09 inHg"
    assert tiles["Pressure"].caption.endswith("over the next 3 hours")
    assert (tiles["UV index"].value, tiles["UV index"].caption) == (
        "2",
        "Low now · peak 3 (moderate)",
    )
    air = tiles["Air quality (US AQI)"]
    assert (air.value, air.caption) == ("54", "Moderate now · PM2.5 7 µg/m³")
    assert air.meter == pytest.approx(54 / 300)
    assert tiles["Visibility"].value == "10+ mi"
    assert tiles["Visibility"].caption == ""  # never lower than now today
    assert tiles["Daylight"].value == "9h 23m"
    assert tiles["Daylight"].caption.startswith("↑ 7:20 AM · ↓ 4:43 PM")


def test_a_future_day_shows_its_own_weather(report) -> None:
    vm = to_detail_view_model(ViewState(report=report), TOMORROW)
    tiles = _tiles(vm)

    assert vm.selected_day == 1
    assert vm.when == "Tuesday, December 29"
    assert (vm.temperature, vm.condition) == ("36°", "Moderate snowfall")
    assert vm.summary == "H 36°  L 16°  ·  80% chance of precipitation"
    assert vm.scene.precipitation is Precipitation.SNOW
    assert vm.scene.phase is DayPhase.DAY
    assert tiles["Precipitation"].value == "0.52 in"
    assert tiles["Precipitation"].caption == "80% chance · snow 5.2 in · over 11 h"
    assert tiles["Wind"].value == "18 mph NNE"
    assert tiles["Pressure"].caption == "Average · falling through the day"
    assert (tiles["Visibility"].value, tiles["Visibility"].caption) == ("0.5 mi", "At the haziest")
    assert tiles["Cloud cover"].value == "95%"
    # Air quality is forecast for the morning only, so "worst" covers what's known.
    assert tiles["Air quality (US AQI)"].caption.endswith("at its worst")


def test_chart_covers_the_selected_day(report) -> None:
    today = to_detail_view_model(ViewState(report=report), TODAY)
    tomorrow = to_detail_view_model(ViewState(report=report), TOMORROW)

    assert len(today.hours) == len(tomorrow.hours) == 24
    assert today.hours[0].label == "12 AM"
    assert [hour.label for hour in today.hours if hour.is_now] == ["2 PM"]
    assert not any(hour.is_now for hour in tomorrow.hours)
    assert today.chart_caption == "24° to 44°, dry"
    assert tomorrow.chart_caption == "16° to 36°, 0.52 in of precipitation"
    assert tomorrow.precipitation_scale == pytest.approx(0.1)  # the minimum: no hour is wetter


def test_a_day_no_longer_forecast_falls_back_to_today(report) -> None:
    vm = to_detail_view_model(ViewState(report=report), date(2026, 12, 1))
    assert vm.selected_day == 0
    assert selected_index(report.forecast.daily, None) == 0


def test_missing_air_quality_is_explained(report) -> None:
    no_air = replace(report, air_quality=None)

    today = _tiles(to_detail_view_model(ViewState(report=no_air), TODAY))
    tomorrow = _tiles(to_detail_view_model(ViewState(report=no_air), TOMORROW))

    assert today["Air quality (US AQI)"].caption == "Unavailable"
    assert tomorrow["Air quality (US AQI)"].caption == "No forecast this far ahead"
    assert today["Air quality (US AQI)"].value == NO_VALUE


def test_every_tile_survives_a_response_without_extra_detail(load_fixture) -> None:
    # The CLI fixture has none of the extra variables: every tile still builds.
    forecast = parse_forecast(
        load_fixture("forecast_full_imperial.json"), ForecastQuery(Units.IMPERIAL, 3, 2)
    )
    data = day_data(WeatherReport(DENVER, forecast), 1)

    tiles = [build(data) for build in TILE_BUILDERS]

    assert len(tiles) == len(TILE_BUILDERS)
    assert {tile.title: tile.value for tile in tiles}["Pressure"] == NO_VALUE


def test_polar_days_have_no_daylight_times(report) -> None:
    daily = list(report.forecast.daily)
    daily[0] = replace(daily[0], sunrise=None, sunset=None)
    polar = replace(report, forecast=replace(report.forecast, daily=tuple(daily)))

    tile = _tiles(to_detail_view_model(ViewState(report=polar), TODAY))["Daylight"]

    assert tile.value == NO_VALUE and "polar" in tile.caption


@pytest.mark.parametrize(
    ("before", "after", "trend"),
    [(1015.0, 1015.6, "Steady"), (1015.0, 1017.0, "Rising"), (1015.0, 1012.0, "Falling")],
)
def test_pressure_trend(before, after, trend) -> None:
    assert pressure_trend(before, after) == trend


def test_nothing_loaded_yet() -> None:
    vm = to_detail_view_model(ViewState(busy=True), None)

    assert (vm.scene, vm.days, vm.tiles, vm.hours) == (IDLE_SCENE, (), (), ())
    assert (vm.status, vm.busy) == ("Waiting for weather…", True)
