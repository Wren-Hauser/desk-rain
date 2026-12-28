"""Open-Meteo Forecast API: pure request building and response parsing, plus one I/O function.

Current, hourly and daily data come back from a single request.
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any

from desk_rain.core.errors import ServiceUnavailableError
from desk_rain.core.http import FetchJson
from desk_rain.core.models import (
    CurrentWeather,
    DailyForecast,
    Forecast,
    ForecastQuery,
    HourlyForecast,
    Location,
    Units,
)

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
HOURLY_VARIABLES = ("temperature_2m", "precipitation_probability", "weather_code", "wind_speed_10m")
DAILY_VARIABLES = (
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_probability_max",
    "sunrise",
    "sunset",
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

type ForecastFetcher = Callable[[Location, ForecastQuery], Forecast]


def fetch_forecast(fetch_json: FetchJson, location: Location, query: ForecastQuery) -> Forecast:
    """Fetch current conditions, plus hourly/daily sections if ``query`` asks for them.

    Raises:
        ServiceUnavailableError: the API failed or returned malformed data.
    """
    payload = fetch_json(FORECAST_URL, build_forecast_params(location, query))
    return parse_forecast(payload, query)


def build_forecast_params(location: Location, query: ForecastQuery) -> dict[str, Any]:
    """Pure: query parameters for a forecast request."""
    params: dict[str, Any] = {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "current": ",".join(CURRENT_VARIABLES),
        "timezone": "auto",  # report times in the location's own timezone
        **_UNIT_PARAMS[query.units],
    }
    if query.hourly_hours:
        params["hourly"] = ",".join(HOURLY_VARIABLES)
        params["forecast_hours"] = query.hourly_hours  # counted from the current hour
    if query.daily_days:
        params["daily"] = ",".join(DAILY_VARIABLES)
        params["forecast_days"] = query.daily_days  # counted from today
    return params


def parse_forecast(payload: dict[str, Any], query: ForecastQuery) -> Forecast:
    """Pure: turn a forecast response into a ``Forecast``.

    Raises:
        ServiceUnavailableError: required fields are missing or malformed.
    """
    try:
        local_tz = _location_timezone(payload)
        return Forecast(
            current=_parse_current(payload["current"], query.units, local_tz),
            hourly=_parse_hourly(payload["hourly"], local_tz) if query.hourly_hours else (),
            daily=_parse_daily(payload["daily"], local_tz) if query.daily_days else (),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError("Open-Meteo returned an unexpected response.") from exc


def _parse_current(current: dict[str, Any], units: Units, local_tz: tzinfo) -> CurrentWeather:
    return CurrentWeather(
        observed_at=_local_datetime(current["time"], local_tz),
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


def _parse_hourly(hourly: dict[str, Any], local_tz: tzinfo) -> tuple[HourlyForecast, ...]:
    # The API returns parallel arrays ("columns"); zip them into one record per hour.
    columns = zip(
        hourly["time"],
        hourly["temperature_2m"],
        hourly["precipitation_probability"],
        hourly["weather_code"],
        hourly["wind_speed_10m"],
        strict=True,
    )
    return tuple(
        HourlyForecast(
            time=_local_datetime(time_text, local_tz),
            temperature=float(temperature),
            precipitation_probability=_optional_int(precipitation_probability),
            weather_code=int(weather_code),
            wind_speed=float(wind_speed),
        )
        for time_text, temperature, precipitation_probability, weather_code, wind_speed in columns
    )


def _parse_daily(daily: dict[str, Any], local_tz: tzinfo) -> tuple[DailyForecast, ...]:
    columns = zip(
        daily["time"],
        daily["weather_code"],
        daily["temperature_2m_max"],
        daily["temperature_2m_min"],
        daily["precipitation_probability_max"],
        daily["sunrise"],
        daily["sunset"],
        strict=True,
    )
    records = []
    for day_text, code, high, low, precip_max, sunrise_text, sunset_text in columns:
        sunrise = _local_datetime(sunrise_text, local_tz)
        sunset = _local_datetime(sunset_text, local_tz)
        # During polar night/day the API reports sunrise == sunset (both midnight).
        has_sun_events = sunrise != sunset
        records.append(
            DailyForecast(
                day=date.fromisoformat(day_text),
                weather_code=int(code),
                temperature_max=float(high),
                temperature_min=float(low),
                precipitation_probability_max=_optional_int(precip_max),
                sunrise=sunrise if has_sun_events else None,
                sunset=sunset if has_sun_events else None,
            )
        )
    return tuple(records)


def _location_timezone(payload: dict[str, Any]) -> tzinfo:
    # With timezone=auto, times are local wall-clock times without an offset
    # (e.g. "2026-12-28T18:30"); the offset and abbreviation are reported separately.
    offset = timedelta(seconds=int(payload.get("utc_offset_seconds", 0)))
    return timezone(offset, payload.get("timezone_abbreviation") or None)


def _local_datetime(time_text: str, local_tz: tzinfo) -> datetime:
    return datetime.fromisoformat(time_text).replace(tzinfo=local_tz)


def _optional_int(value: Any) -> int | None:
    return None if value is None else int(value)
