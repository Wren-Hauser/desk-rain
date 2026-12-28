"""Pure value formatters shared by every front end (CLI renderers, GUI)."""

from datetime import date, datetime, timedelta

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


HPA_PER_INHG = 33.8639
FEET_PER_MILE = 5280
VISIBILITY_CAP = 10  # miles or km: beyond this, visibility is simply "clear"


def format_pressure(hpa: float, units: Units) -> str:
    """Sea-level pressure: inches of mercury (imperial) or hectopascals (metric)."""
    if units is Units.IMPERIAL:
        return f"{hpa / HPA_PER_INHG:.2f} inHg"
    return f"{round(hpa)} hPa"


def format_visibility(value: float, units: Units) -> str:
    """``value`` is in feet (imperial) or metres (metric), as Open-Meteo reports it."""
    distance, unit = (
        (value / FEET_PER_MILE, "mi") if units is Units.IMPERIAL else (value / 1000, "km")
    )
    if distance >= VISIBILITY_CAP:
        return f"{VISIBILITY_CAP}+ {unit}"
    return f"{distance:.1f} {unit}" if distance < 1 else f"{round(distance)} {unit}"


def format_snowfall(value: float, units: Units) -> str:
    """Snowfall comes in inches (imperial) or centimetres (metric)."""
    return f"{value:.1f} {'in' if units is Units.IMPERIAL else 'cm'}"


def format_duration(span: timedelta) -> str:
    """``"9h 22m"``."""
    minutes = round(span.total_seconds() / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m"


# Upper bounds of each category: (WHO/EPA UV index), (US EPA AQI).
_UV_CATEGORIES = ((2, "Low"), (5, "Moderate"), (7, "High"), (10, "Very high"))
_US_AQI_CATEGORIES = (
    (50, "Good"),
    (100, "Moderate"),
    (150, "Unhealthy for sensitive groups"),
    (200, "Unhealthy"),
    (300, "Very unhealthy"),
)


def describe_uv_index(value: float) -> str:
    rounded = round(value)
    return next((name for bound, name in _UV_CATEGORIES if rounded <= bound), "Extreme")


def describe_us_aqi(value: int) -> str:
    return next((name for bound, name in _US_AQI_CATEGORIES if value <= bound), "Hazardous")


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
