"""Weather alerts worth interrupting someone for: rain starting soon, and severe conditions.

Pure: front ends decide how to show them. Every alert has a ``key`` naming the event it's
about (place, kind and hour or day), so a front end can show each event once even though the
same forecast is fetched over and over.
"""

from dataclasses import dataclass
from datetime import timedelta

from desk_rain.core.formatting import format_hour, format_wind_speed
from desk_rain.core.models import Units, WeatherReport, location_display_name
from desk_rain.core.wmo_codes import describe_weather_code

RAIN_SOON_WINDOW = timedelta(hours=1)
SEVERE_WINDOW = timedelta(hours=3)
RAIN_SOON_PROBABILITY = 70  # percent

SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})
PRECIPITATION_CODES = frozenset(
    {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 97, 99} | SNOW_CODES
)
SEVERE_CODES = frozenset({65, 67, 75, 82, 86, 95, 96, 97, 99})
# Roughly "strong breeze" upwards: loose things start blowing around.
SEVERE_WIND = {Units.IMPERIAL: 40.0, Units.METRIC: 64.0}


@dataclass(frozen=True, slots=True)
class Alert:
    key: str
    title: str
    message: str


def weather_alerts(report: WeatherReport) -> tuple[Alert, ...]:
    """Alerts for ``report``. Needs the hourly forecast to look ahead; without it, only current
    conditions are considered."""
    return tuple(alert for alert in (_rain_soon(report), _severe(report)) if alert is not None)


def _rain_soon(report: WeatherReport) -> Alert | None:
    current = report.forecast.current
    if current.weather_code in PRECIPITATION_CODES:
        return None  # already raining: nothing new to say
    now = current.observed_at
    for hour in report.forecast.hourly:
        if not now < hour.time <= now + RAIN_SOON_WINDOW:
            continue
        likely = hour.weather_code in PRECIPITATION_CODES or (
            (hour.precipitation_probability or 0) >= RAIN_SOON_PROBABILITY
        )
        if not likely:
            continue
        kind = "Snow" if hour.weather_code in SNOW_CODES else "Rain"
        place = location_display_name(report.location)
        chance = (
            f" ({hour.precipitation_probability}% chance)"
            if hour.precipitation_probability is not None
            else ""
        )
        return Alert(
            key=f"soon:{place}:{hour.time.isoformat()}",
            title=f"{kind} soon",
            message=f"{kind} likely in {place} around {format_hour(hour.time)}{chance}.",
        )
    return None


def _severe(report: WeatherReport) -> Alert | None:
    current = report.forecast.current
    place = location_display_name(report.location)
    wind_limit = SEVERE_WIND[current.units]
    # (when, weather code, wind speed): now first, then the next few hours.
    upcoming = [(None, current.weather_code, current.wind_speed)] + [
        (hour.time, hour.weather_code, hour.wind_speed)
        for hour in report.forecast.hourly
        if current.observed_at < hour.time <= current.observed_at + SEVERE_WINDOW
    ]
    for when, code, wind_speed in upcoming:
        if code in SEVERE_CODES:
            what = describe_weather_code(code)
        elif wind_speed >= wind_limit:
            what = f"Strong wind ({format_wind_speed(wind_speed, current.units)})"
        else:
            continue
        timing = "now" if when is None else f"around {format_hour(when)}"
        # One alert per place, kind of weather and day.
        day = (when or current.observed_at).date().isoformat()
        return Alert(
            key=f"severe:{place}:{what.split(' (')[0]}:{day}",
            title="Severe weather",
            message=f"{what} in {place} {timing}.",
        )
    return None
