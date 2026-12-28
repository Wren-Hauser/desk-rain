"""Pure value formatters shared by every front end (CLI renderers, GUI)."""

from datetime import date, datetime

from desk_rain.core.compass import degrees_to_compass
from desk_rain.core.models import UNIT_LABELS, CurrentWeather, Units

MISSING = "-"


def format_temperature(value: float, units: Units) -> str:
    return f"{round(value)}{UNIT_LABELS[units].temperature}"


def format_degrees(value: float) -> str:
    """``"49°"``: a temperature without its unit, for compact displays."""
    return f"{round(value)}°"


def format_wind_speed(value: float, units: Units) -> str:
    return f"{round(value)} {UNIT_LABELS[units].wind_speed}"


def format_precipitation(value: float, units: Units) -> str:
    labels = UNIT_LABELS[units]
    return f"{value:.{labels.precipitation_decimals}f} {labels.precipitation}"


def format_percent(value: int | None) -> str:
    return MISSING if value is None else f"{value}%"


def describe_current_wind(current: CurrentWeather) -> str:
    if round(current.wind_speed) == 0:
        return "Wind calm"  # direction is meaningless with no wind
    speed = format_wind_speed(current.wind_speed, current.units)
    return f"Wind {speed} {degrees_to_compass(current.wind_direction_degrees)}"


def format_clock_time(moment: datetime | None, *, with_zone: bool = False) -> str:
    """``"2:15 PM"`` (optionally ``"2:15 PM MST"``)."""
    if moment is None:
        return MISSING
    # Built by hand: strftime's no-padding hour ("%-I") isn't supported on Windows.
    text = f"{_hour_12(moment)}:{moment.minute:02d} {_meridiem(moment)}"
    return f"{text} {moment.strftime('%Z')}".rstrip() if with_zone else text


def format_hour(moment: datetime) -> str:
    """``"3 PM"``: hourly forecasts always start on the hour."""
    return f"{_hour_12(moment)} {_meridiem(moment)}"


def format_day(day: date, *, is_first: bool) -> str:
    # The daily forecast starts on the location's current date.
    return "Today" if is_first else f"{day:%a %b} {day.day}"


def _hour_12(moment: datetime) -> int:
    return moment.hour % 12 or 12


def _meridiem(moment: datetime) -> str:
    return "AM" if moment.hour < 12 else "PM"
