"""The single entry point front ends call.

It composes a location source and a forecast fetcher, both passed in as plain functions, so
the CLI and a future GUI share one code path and tests can pass lambdas.
"""

from desk_rain.core.location import LocationSource
from desk_rain.core.models import ForecastQuery, WeatherReport
from desk_rain.core.weather_client import ForecastFetcher


def get_report(
    locate: LocationSource, fetch_forecast: ForecastFetcher, query: ForecastQuery
) -> WeatherReport:
    location = locate()
    return WeatherReport(location=location, forecast=fetch_forecast(location, query))
