"""Turns a ``WeatherReport`` into terminal output. Pure functions: no I/O."""

import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

from desk_rain.core.compass import degrees_to_compass
from desk_rain.core.models import UNIT_LABELS, WeatherReport, location_display_name
from desk_rain.core.wmo_codes import describe_weather_code


def render_text(report: WeatherReport) -> str:
    current = report.current
    labels = UNIT_LABELS[current.units]
    temperature = f"{round(current.temperature)}{labels.temperature}"
    feels_like = f"{round(current.apparent_temperature)}{labels.temperature}"
    precipitation = f"{current.precipitation:.{labels.precipitation_decimals}f}"

    return "\n".join(
        [
            location_display_name(report.location),
            f"{describe_weather_code(current.weather_code)} · {temperature} "
            f"(feels like {feels_like})",
            f"Humidity {current.relative_humidity}% · {_describe_wind(report)} · "
            f"Precip {precipitation} {labels.precipitation}",
            f"Updated {_format_clock_time(current.observed_at)}",
        ]
    )


def render_json(report: WeatherReport) -> str:
    """Stable, machine-readable output for scripting (``--json``)."""
    data = asdict(report)
    data["location"]["display_name"] = location_display_name(report.location)
    data["current"]["description"] = describe_weather_code(report.current.weather_code)
    return json.dumps(data, indent=2, default=_json_default, ensure_ascii=False)


def _describe_wind(report: WeatherReport) -> str:
    current = report.current
    speed = round(current.wind_speed)
    if speed == 0:
        return "Wind calm"  # direction is meaningless with no wind
    direction = degrees_to_compass(current.wind_direction_degrees)
    return f"Wind {speed} {UNIT_LABELS[current.units].wind_speed} {direction}"


def _format_clock_time(moment: datetime) -> str:
    # Built by hand: strftime's no-padding hour ("%-I") isn't supported on Windows.
    hour_12 = moment.hour % 12 or 12
    meridiem = "AM" if moment.hour < 12 else "PM"
    zone = moment.strftime("%Z")
    return f"{hour_12}:{moment.minute:02d} {meridiem} {zone}".rstrip()


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Cannot serialise {type(value).__name__}")
