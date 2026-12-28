"""Plain-text and JSON rendering of a ``WeatherReport``. Pure functions: no I/O."""

import json
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

from desk_rain.core.formatting import (
    describe_current_wind,
    format_clock_time,
    format_day,
    format_hour,
    format_percent,
    format_precipitation,
    format_temperature,
    format_wind_speed,
)
from desk_rain.core.models import (
    DailyForecast,
    HourlyForecast,
    Units,
    WeatherReport,
    location_display_name,
)
from desk_rain.core.wmo_codes import describe_weather_code


def render_text(report: WeatherReport) -> str:
    """Current conditions, then any forecast tables, separated by blank lines."""
    tables = [
        [table.title, *_align(table.headers, table.rows)] for table in forecast_tables(report)
    ]
    return "\n\n".join("\n".join(lines) for lines in [_current_lines(report), *tables])


def render_json(report: WeatherReport) -> str:
    """Stable, machine-readable output for scripting (``--json``)."""
    forecast = report.forecast
    data = {
        "location": asdict(report.location)
        | {"display_name": location_display_name(report.location)},
        "current": _with_description(asdict(forecast.current), forecast.current.weather_code),
        "hourly": [_with_description(asdict(hour), hour.weather_code) for hour in forecast.hourly],
        "daily": [_with_description(asdict(day), day.weather_code) for day in forecast.daily],
    }
    return json.dumps(data, indent=2, default=_json_default, ensure_ascii=False)


@dataclass(frozen=True, slots=True)
class ForecastTable:
    """Display-ready cells, shared by the plain and rich renderers."""

    title: str
    headers: tuple[str, ...]
    rows: list[tuple[str, ...]]


HOURLY_HEADERS = ("Time", "Temp", "Precip", "Wind", "Conditions")
DAILY_HEADERS = ("Day", "High", "Low", "Precip", "Sunrise", "Sunset", "Conditions")


def _hourly_rows(hours: tuple[HourlyForecast, ...], units: Units) -> list[tuple[str, ...]]:
    return [
        (
            format_hour(hour.time),
            format_temperature(hour.temperature, units),
            format_percent(hour.precipitation_probability),
            format_wind_speed(hour.wind_speed, units),
            describe_weather_code(hour.weather_code),
        )
        for hour in hours
    ]


def _daily_rows(days: tuple[DailyForecast, ...], units: Units) -> list[tuple[str, ...]]:
    return [
        (
            format_day(day.day, is_first=index == 0),
            format_temperature(day.temperature_max, units),
            format_temperature(day.temperature_min, units),
            format_percent(day.precipitation_probability_max),
            format_clock_time(day.sunrise),
            format_clock_time(day.sunset),
            describe_weather_code(day.weather_code),
        )
        for index, day in enumerate(days)
    ]


def forecast_tables(report: WeatherReport) -> list[ForecastTable]:
    """One table per requested forecast section (none when only current weather was asked for)."""
    forecast, units = report.forecast, report.forecast.current.units
    tables = []
    if forecast.hourly:
        rows = _hourly_rows(forecast.hourly, units)
        tables.append(ForecastTable(f"Next {len(rows)} hours", HOURLY_HEADERS, rows))
    if forecast.daily:
        rows = _daily_rows(forecast.daily, units)
        tables.append(ForecastTable(f"Next {len(rows)} days", DAILY_HEADERS, rows))
    return tables


def _current_lines(report: WeatherReport) -> list[str]:
    current = report.forecast.current
    temperature = format_temperature(current.temperature, current.units)
    feels_like = format_temperature(current.apparent_temperature, current.units)
    return [
        location_display_name(report.location),
        f"{describe_weather_code(current.weather_code)} · {temperature} "
        f"(feels like {feels_like})",
        f"Humidity {current.relative_humidity}% · {describe_current_wind(current)} · "
        f"Precip {format_precipitation(current.precipitation, current.units)}",
        f"Updated {format_clock_time(current.observed_at, with_zone=True)}",
    ]


def _align(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    """Left-align the text columns (first and last); right-align the numbers between."""
    widths = [max(len(cell) for cell in column) for column in zip(headers, *rows, strict=True)]
    text_columns = {0, len(headers) - 1}

    def format_row(cells: tuple[str, ...]) -> str:
        padded = [
            cell.ljust(width) if index in text_columns else cell.rjust(width)
            for index, (cell, width) in enumerate(zip(cells, widths, strict=True))
        ]
        return ("  " + "  ".join(padded)).rstrip()

    return [format_row(headers), *(format_row(row) for row in rows)]


def _with_description(record: dict[str, Any], weather_code: int) -> dict[str, Any]:
    return record | {"description": describe_weather_code(weather_code)}


def _json_default(value: date | datetime) -> str:
    return value.isoformat()  # the only non-JSON types in the models
