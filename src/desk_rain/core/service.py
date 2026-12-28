"""The single entry point front ends call.

It composes a location source and a weather fetcher, both passed in as plain functions, so the
CLI and a future GUI share one code path, tests can pass lambdas, and caching can be added
later by wrapping either function.
"""

from desk_rain.core.location import LocationSource
from desk_rain.core.models import Units, WeatherReport
from desk_rain.core.weather_client import WeatherFetcher


def get_current_report(
    locate: LocationSource, fetch_weather: WeatherFetcher, units: Units
) -> WeatherReport:
    location = locate()
    return WeatherReport(location=location, current=fetch_weather(location, units))
