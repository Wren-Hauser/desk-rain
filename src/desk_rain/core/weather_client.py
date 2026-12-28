"""Open-Meteo Forecast API: pure request building and response parsing, plus one I/O function."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.http import get_json
from desk_rain.core.models import CurrentWeather, Location, Units

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

CURRENT_VARIABLES = (
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "weather_code",
    "wind_speed_10m",
    "wind_direction_10m",
    "is_day",
)

# Open-Meteo defaults to metric, so only imperial needs explicit unit parameters.
_UNIT_PARAMS: dict[Units, dict[str, str]] = {
    Units.IMPERIAL: {
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
    },
    Units.METRIC: {},
}

type WeatherFetcher = Callable[[Location, Units], CurrentWeather]


def fetch_current_weather(
    http_client: httpx.Client, location: Location, units: Units
) -> CurrentWeather:
    """Fetch current conditions for ``location``.

    Raises:
        ServiceUnavailableError: the API failed or returned malformed data.
    """
    payload = get_json(http_client, FORECAST_URL, params=build_forecast_params(location, units))
    return parse_current_weather(payload, units)


def build_forecast_params(location: Location, units: Units) -> dict[str, Any]:
    """Pure: query parameters for a current-conditions request."""
    return {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "current": ",".join(CURRENT_VARIABLES),
        "timezone": "auto",  # report time in the location's own timezone
        **_UNIT_PARAMS[units],
    }


def parse_current_weather(payload: dict[str, Any], units: Units) -> CurrentWeather:
    """Pure: turn a forecast response into ``CurrentWeather``.

    Raises:
        ServiceUnavailableError: required fields are missing or malformed.
    """
    try:
        current = payload["current"]
        return CurrentWeather(
            observed_at=_local_time(current["time"], payload),
            temperature=float(current["temperature_2m"]),
            apparent_temperature=float(current["apparent_temperature"]),
            relative_humidity=int(current["relative_humidity_2m"]),
            precipitation=float(current["precipitation"]),
            weather_code=int(current["weather_code"]),
            wind_speed=float(current["wind_speed_10m"]),
            wind_direction_degrees=int(current["wind_direction_10m"]),
            is_day=bool(current["is_day"]),
            units=units,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError("Open-Meteo returned an unexpected response.") from exc


def _local_time(time_text: str, payload: dict[str, Any]) -> datetime:
    # With timezone=auto, "time" is local wall-clock time without an offset
    # (e.g. "2026-12-28T18:30"); the offset and abbreviation are reported separately.
    offset = timedelta(seconds=int(payload.get("utc_offset_seconds", 0)))
    tz = timezone(offset, payload.get("timezone_abbreviation") or None)
    return datetime.fromisoformat(time_text).replace(tzinfo=tz)
