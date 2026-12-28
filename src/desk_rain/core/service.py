"""The single entry point front ends call.

It composes a location source and a forecast fetcher, both passed in as plain functions, so
the CLI and the GUI share one code path and tests can pass lambdas.
"""

import logging

from desk_rain.core.air_quality import AirQualityFetcher
from desk_rain.core.errors import DeskRainError
from desk_rain.core.location import LocationSource
from desk_rain.core.models import AirQuality, ForecastQuery, Location, WeatherReport
from desk_rain.core.weather_client import ForecastFetcher

logger = logging.getLogger(__name__)


def get_report(
    locate: LocationSource,
    fetch_forecast: ForecastFetcher,
    query: ForecastQuery,
    *,
    fetch_air_quality: AirQualityFetcher | None = None,
) -> WeatherReport:
    """The weather for one place. With ``fetch_air_quality``, air quality is added too. It's a
    nice-to-have: if it fails, the report still comes back, with ``air_quality=None``."""
    location = locate()
    forecast = fetch_forecast(location, query)
    air_quality = None
    if fetch_air_quality is not None:
        days = max(query.daily_days, query.hourly_days, 1)
        air_quality = _air_quality_or_none(fetch_air_quality, location, days)
    return WeatherReport(location=location, forecast=forecast, air_quality=air_quality)


def _air_quality_or_none(
    fetch_air_quality: AirQualityFetcher, location: Location, days: int
) -> AirQuality | None:
    try:
        return fetch_air_quality(location, days)
    except DeskRainError as exc:
        logger.warning("Air quality unavailable: %s", exc)
        return None
