"""Open-Meteo Forecast API: pure request building and response parsing, plus one I/O function.

Current, hourly and daily data come back from a single request.
"""

from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta, timezone, tzinfo
from types import MappingProxyType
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

type Convert = Callable[[Any], Any]
type Extras = Mapping[str, tuple[str, Convert]]  # model field -> (API variable, converter)


def optional(convert: Convert) -> Convert:
    """Wrap ``convert`` so a null (or absent) value stays None."""
    return lambda value: None if value is None else convert(value)


OPTIONAL_INT, OPTIONAL_FLOAT = optional(int), optional(float)
_OPTIONAL_DURATION = optional(lambda seconds: timedelta(seconds=float(seconds)))

# Optional extra detail. A variable the response leaves out parses as None, so adding one here
# never breaks an older cached response.
_CURRENT_EXTRAS: Extras = MappingProxyType(
    {
        "pressure": ("pressure_msl", OPTIONAL_FLOAT),
        "dew_point": ("dew_point_2m", OPTIONAL_FLOAT),
        "cloud_cover": ("cloud_cover", OPTIONAL_INT),
        "cloud_cover_low": ("cloud_cover_low", OPTIONAL_INT),
        "cloud_cover_mid": ("cloud_cover_mid", OPTIONAL_INT),
        "cloud_cover_high": ("cloud_cover_high", OPTIONAL_INT),
        "wind_gusts": ("wind_gusts_10m", OPTIONAL_FLOAT),
        "uv_index": ("uv_index", OPTIONAL_FLOAT),
        "visibility": ("visibility", OPTIONAL_FLOAT),
    }
)
_HOURLY_EXTRAS: Extras = MappingProxyType(
    {
        "precipitation": ("precipitation", OPTIONAL_FLOAT),
        "relative_humidity": ("relative_humidity_2m", OPTIONAL_INT),
        "dew_point": ("dew_point_2m", OPTIONAL_FLOAT),
        "pressure": ("pressure_msl", OPTIONAL_FLOAT),
        "wind_gusts": ("wind_gusts_10m", OPTIONAL_FLOAT),
        "wind_direction_degrees": ("wind_direction_10m", OPTIONAL_INT),
        "uv_index": ("uv_index", OPTIONAL_FLOAT),
        "cloud_cover": ("cloud_cover", OPTIONAL_INT),
        "cloud_cover_low": ("cloud_cover_low", OPTIONAL_INT),
        "cloud_cover_mid": ("cloud_cover_mid", OPTIONAL_INT),
        "cloud_cover_high": ("cloud_cover_high", OPTIONAL_INT),
        "visibility": ("visibility", OPTIONAL_FLOAT),
    }
)
_DAILY_EXTRAS: Extras = MappingProxyType(
    {
        "apparent_temperature_max": ("apparent_temperature_max", OPTIONAL_FLOAT),
        "apparent_temperature_min": ("apparent_temperature_min", OPTIONAL_FLOAT),
        "precipitation_sum": ("precipitation_sum", OPTIONAL_FLOAT),
        "rain_sum": ("rain_sum", OPTIONAL_FLOAT),
        "showers_sum": ("showers_sum", OPTIONAL_FLOAT),  # folded into rain_sum when parsed
        "snowfall_sum": ("snowfall_sum", OPTIONAL_FLOAT),
        "precipitation_hours": ("precipitation_hours", OPTIONAL_FLOAT),
        "wind_speed_max": ("wind_speed_10m_max", OPTIONAL_FLOAT),
        "wind_gusts_max": ("wind_gusts_10m_max", OPTIONAL_FLOAT),
        "wind_direction_dominant": ("wind_direction_10m_dominant", OPTIONAL_INT),
        "uv_index_max": ("uv_index_max", OPTIONAL_FLOAT),
        "daylight": ("daylight_duration", _OPTIONAL_DURATION),
        "sunshine": ("sunshine_duration", _OPTIONAL_DURATION),
    }
)


def _with_extras(required: tuple[str, ...], extras: Extras) -> tuple[str, ...]:
    return required + tuple(variable for variable, _ in extras.values())


CURRENT_VARIABLES = _with_extras(
    (
        "temperature_2m",
        "apparent_temperature",
        "relative_humidity_2m",
        "precipitation",
        "weather_code",
        "wind_speed_10m",
        "wind_direction_10m",
        "is_day",
    ),
    _CURRENT_EXTRAS,
)
HOURLY_VARIABLES = _with_extras(
    ("temperature_2m", "precipitation_probability", "weather_code", "wind_speed_10m"),
    _HOURLY_EXTRAS,
)
DAILY_VARIABLES = _with_extras(
    (
        "weather_code",
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_probability_max",
        "sunrise",
        "sunset",
    ),
    _DAILY_EXTRAS,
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
    """Pure: query parameters for a forecast request.

    Raises:
        ValueError: ``query`` sets both ``hourly_hours`` and ``hourly_days``.
    """
    if query.hourly_hours and query.hourly_days:
        raise ValueError("set hourly_hours or hourly_days, not both")
    params: dict[str, Any] = {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "current": ",".join(CURRENT_VARIABLES),
        "timezone": "auto",  # report times in the location's own timezone
        **_UNIT_PARAMS[query.units],
    }
    if query.hourly_hours or query.hourly_days:
        params["hourly"] = ",".join(HOURLY_VARIABLES)
    if query.hourly_hours:
        params["forecast_hours"] = query.hourly_hours  # counted from the current hour
    if query.daily_days:
        params["daily"] = ",".join(DAILY_VARIABLES)
    # Without forecast_hours, hourly data covers forecast_days whole days from midnight.
    days = max(query.daily_days, query.hourly_days)
    if days:
        params["forecast_days"] = days  # counted from today
    return params


def parse_forecast(payload: dict[str, Any], query: ForecastQuery) -> Forecast:
    """Pure: turn a forecast response into a ``Forecast``.

    Raises:
        ServiceUnavailableError: required fields are missing or malformed.
    """
    try:
        local_tz = location_timezone(payload)
        hourly: tuple[HourlyForecast, ...] = ()
        if query.hourly_hours or query.hourly_days:
            hourly = _parse_hourly(payload["hourly"], local_tz)
        if query.hourly_days:
            # forecast_days may be larger, for the daily section: keep the days asked for.
            hourly = hourly[: query.hourly_days * 24]
        return Forecast(
            current=_parse_current(payload["current"], query.units, local_tz),
            hourly=hourly,
            daily=_parse_daily(payload["daily"], local_tz) if query.daily_days else (),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError("Open-Meteo returned an unexpected response.") from exc


def _parse_current(current: dict[str, Any], units: Units, local_tz: tzinfo) -> CurrentWeather:
    return CurrentWeather(
        observed_at=local_datetime(current["time"], local_tz),
        temperature=float(current["temperature_2m"]),
        apparent_temperature=float(current["apparent_temperature"]),
        relative_humidity=int(current["relative_humidity_2m"]),
        precipitation=float(current["precipitation"]),
        weather_code=int(current["weather_code"]),
        wind_speed=float(current["wind_speed_10m"]),
        wind_direction_degrees=int(current["wind_direction_10m"]),
        is_day=bool(current["is_day"]),
        units=units,
        **{
            field: convert(current.get(variable))
            for field, (variable, convert) in _CURRENT_EXTRAS.items()
        },
    )


def extra_columns(section: dict[str, Any], extras: Extras, length: int) -> list[dict[str, Any]]:
    """Pure: per row, the optional columns as model keyword arguments (None where absent).

    Raises:
        ValueError: a column that is present has the wrong length.
    """
    rows: list[dict[str, Any]] = [{} for _ in range(length)]
    for field, (variable, convert) in extras.items():
        column = section.get(variable)
        if column is None:
            column = [None] * length
        if len(column) != length:
            raise ValueError(f"column {variable} has {len(column)} values, expected {length}")
        for row, value in zip(rows, column, strict=True):
            row[field] = convert(value)
    return rows


def _parse_hourly(hourly: dict[str, Any], local_tz: tzinfo) -> tuple[HourlyForecast, ...]:
    # The API returns parallel arrays ("columns"); zip them into one record per hour.
    columns = zip(
        hourly["time"],
        hourly["temperature_2m"],
        hourly["precipitation_probability"],
        hourly["weather_code"],
        hourly["wind_speed_10m"],
        extra_columns(hourly, _HOURLY_EXTRAS, len(hourly["time"])),
        strict=True,
    )
    return tuple(
        HourlyForecast(
            time=local_datetime(time_text, local_tz),
            temperature=float(temperature),
            precipitation_probability=OPTIONAL_INT(chance),
            weather_code=int(weather_code),
            wind_speed=float(wind_speed),
            **extras,
        )
        for time_text, temperature, chance, weather_code, wind_speed, extras in columns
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
        extra_columns(daily, _DAILY_EXTRAS, len(daily["time"])),
        strict=True,
    )
    records = []
    for day_text, code, high, low, precip_max, sunrise_text, sunset_text, extras in columns:
        sunrise = local_datetime(sunrise_text, local_tz)
        sunset = local_datetime(sunset_text, local_tz)
        # During polar night/day the API reports sunrise == sunset (both midnight).
        has_sun_events = sunrise != sunset
        # Open-Meteo reports showers apart from rain; to a reader both are rain.
        showers = extras.pop("showers_sum")
        if extras["rain_sum"] is not None and showers is not None:
            extras["rain_sum"] += showers
        records.append(
            DailyForecast(
                day=date.fromisoformat(day_text),
                weather_code=int(code),
                temperature_max=float(high),
                temperature_min=float(low),
                precipitation_probability_max=OPTIONAL_INT(precip_max),
                sunrise=sunrise if has_sun_events else None,
                sunset=sunset if has_sun_events else None,
                **extras,
            )
        )
    return tuple(records)


def location_timezone(payload: dict[str, Any]) -> tzinfo:
    """The fixed-offset timezone of an Open-Meteo response requested with ``timezone=auto``.

    Times come back as local wall-clock times without an offset (e.g. "2026-12-28T18:30");
    the offset and abbreviation are reported separately.
    """
    offset = timedelta(seconds=int(payload.get("utc_offset_seconds", 0)))
    return timezone(offset, payload.get("timezone_abbreviation") or None)


def local_datetime(time_text: str, local_tz: tzinfo) -> datetime:
    return datetime.fromisoformat(time_text).replace(tzinfo=local_tz)
