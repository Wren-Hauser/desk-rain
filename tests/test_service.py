"""Composition test: no HTTP at all, just plain functions passed in."""

import logging
from datetime import UTC, datetime

from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.models import (
    AirQuality,
    CurrentWeather,
    Forecast,
    ForecastQuery,
    Units,
    make_location,
)
from desk_rain.core.service import get_report

LONDON = make_location(51.5, -0.12, city="London")
FORECAST = Forecast(
    CurrentWeather(datetime(2026, 12, 28, 18, 30, tzinfo=UTC), 50.0, 43.0, 64, 0.0, 3, 8.0, 270,
                   is_day=False, units=Units.METRIC)  # fmt: skip
)


def test_forecast_is_fetched_for_the_located_place() -> None:
    requested = []
    query = ForecastQuery(Units.METRIC, hourly_hours=12)

    def recording_fetcher(location, query):
        requested.append((location, query))
        return FORECAST

    report = get_report(lambda: LONDON, recording_fetcher, query)

    assert requested == [(LONDON, query)]
    assert (report.location, report.forecast) == (LONDON, FORECAST)


def test_air_quality_is_fetched_for_the_same_place_and_days() -> None:
    requested = []
    air = AirQuality(current=None)

    def fetch_air(location, days):
        requested.append((location, days))
        return air

    query = ForecastQuery(Units.METRIC, daily_days=7, hourly_days=7)
    report = get_report(lambda: LONDON, lambda *_: FORECAST, query, fetch_air_quality=fetch_air)

    assert requested == [(LONDON, 7)]
    assert report.air_quality is air


def test_air_quality_failure_still_returns_the_weather(caplog) -> None:
    def broken(location, days):
        raise ServiceUnavailableError("Could not reach air-quality-api.open-meteo.com.")

    with caplog.at_level(logging.WARNING, logger="desk_rain"):
        report = get_report(
            lambda: LONDON,
            lambda *_: FORECAST,
            ForecastQuery(Units.METRIC),
            fetch_air_quality=broken,
        )

    assert (report.forecast, report.air_quality) == (FORECAST, None)
    assert "Air quality unavailable" in caplog.text


def test_air_quality_is_opt_in() -> None:
    assert (
        get_report(lambda: LONDON, lambda *_: FORECAST, ForecastQuery(Units.METRIC)).air_quality
        is None
    )
