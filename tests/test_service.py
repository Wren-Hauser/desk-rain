"""Composition test: no HTTP at all, just plain functions passed in."""

from datetime import UTC, datetime

from desk_rain.core.models import CurrentWeather, Forecast, ForecastQuery, Units, make_location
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
