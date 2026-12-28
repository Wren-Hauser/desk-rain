"""Open-Meteo Air Quality API (CAMS forecasts): pure request building and parsing, plus one I/O
function. Same shape as ``weather_client``.

Values don't depend on the unit system: AQI is an index and pollutants are in µg/m³.
"""

from collections.abc import Callable, Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Any

from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.http import FetchJson
from desk_rain.core.models import AirQuality, AirQualityReading, Location
from desk_rain.core.weather_client import (
    OPTIONAL_FLOAT,
    OPTIONAL_INT,
    Extras,
    extra_columns,
    local_datetime,
    location_timezone,
)

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
MAX_FORECAST_DAYS = 7  # the API's limit; the models themselves reach about 5 days

_READING_FIELDS: Extras = MappingProxyType(
    {
        "us_aqi": ("us_aqi", OPTIONAL_INT),
        "european_aqi": ("european_aqi", OPTIONAL_INT),
        "pm2_5": ("pm2_5", OPTIONAL_FLOAT),
        "pm10": ("pm10", OPTIONAL_FLOAT),
        "ozone": ("ozone", OPTIONAL_FLOAT),
        "nitrogen_dioxide": ("nitrogen_dioxide", OPTIONAL_FLOAT),
    }
)
AIR_QUALITY_VARIABLES = tuple(variable for variable, _ in _READING_FIELDS.values())

type AirQualityFetcher = Callable[[Location, int], AirQuality]  # (location, days) -> AirQuality


def fetch_air_quality(fetch_json: FetchJson, location: Location, days: int) -> AirQuality:
    """Current air quality and an hourly forecast for ``days`` days from midnight today.

    Raises:
        ServiceUnavailableError: the API failed or returned malformed data.
    """
    payload = fetch_json(AIR_QUALITY_URL, build_air_quality_params(location, days))
    return parse_air_quality(payload)


def build_air_quality_params(location: Location, days: int) -> dict[str, Any]:
    """Pure: query parameters. ``days`` is clamped to what the API accepts."""
    variables = ",".join(AIR_QUALITY_VARIABLES)
    return {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "current": variables,
        "hourly": variables,
        "timezone": "auto",
        "forecast_days": max(1, min(days, MAX_FORECAST_DAYS)),
    }


def parse_air_quality(payload: dict[str, Any]) -> AirQuality:
    """Pure: turn an air-quality response into ``AirQuality``.

    Raises:
        ServiceUnavailableError: required fields are missing or malformed.
    """
    try:
        local_tz = location_timezone(payload)
        current = payload.get("current")
        hourly = payload.get("hourly") or {"time": []}
        times = hourly["time"]
        return AirQuality(
            current=(
                _reading(local_datetime(current["time"], local_tz), current) if current else None
            ),
            hourly=tuple(
                AirQualityReading(local_datetime(time_text, local_tz), **values)
                for time_text, values in zip(
                    times, extra_columns(hourly, _READING_FIELDS, len(times)), strict=True
                )
            ),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError(
            "Open-Meteo returned an unexpected air quality response."
        ) from exc


def _reading(time: datetime, values: Mapping[str, Any]) -> AirQualityReading:
    fields = {
        field: convert(values.get(name)) for field, (name, convert) in _READING_FIELDS.items()
    }
    return AirQualityReading(time, **fields)
