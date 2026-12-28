"""Domain data and the pure functions that operate on it.

Records are immutable dataclasses with no methods; behaviour lives in module-level functions
and lookup tables so data and logic can evolve independently.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType


class Units(StrEnum):
    """Measurement system. Values double as CLI choices."""

    IMPERIAL = "imperial"
    METRIC = "metric"


@dataclass(frozen=True, slots=True)
class UnitLabels:
    temperature: str
    wind_speed: str
    precipitation: str
    precipitation_decimals: int


UNIT_LABELS: Mapping[Units, UnitLabels] = MappingProxyType(
    {
        # Hundredths of an inch and tenths of a millimetre are the usual reporting precision.
        Units.IMPERIAL: UnitLabels("°F", "mph", "in", precipitation_decimals=2),
        Units.METRIC: UnitLabels("°C", "km/h", "mm", precipitation_decimals=1),
    }
)


@dataclass(frozen=True, slots=True)
class Location:
    """Build with ``make_location`` so coordinates are validated."""

    latitude: float
    longitude: float
    city: str | None = None
    region: str | None = None
    country: str | None = None


@dataclass(frozen=True, slots=True)
class CurrentWeather:
    """Current conditions, in the units they were requested in."""

    observed_at: datetime  # timezone-aware, in the location's local time
    temperature: float
    apparent_temperature: float
    relative_humidity: int  # percent
    precipitation: float
    weather_code: int  # WMO code, see wmo_codes.py
    wind_speed: float
    wind_direction_degrees: int
    is_day: bool
    units: Units


@dataclass(frozen=True, slots=True)
class HourlyForecast:
    time: datetime  # timezone-aware, start of the hour
    temperature: float
    precipitation_probability: int | None  # percent; None when the model doesn't provide it
    weather_code: int
    wind_speed: float


@dataclass(frozen=True, slots=True)
class DailyForecast:
    day: date
    weather_code: int
    temperature_max: float
    temperature_min: float
    precipitation_probability_max: int | None
    sunrise: datetime | None  # None during polar night/day, when there is no sunrise
    sunset: datetime | None


@dataclass(frozen=True, slots=True)
class ForecastQuery:
    """What to ask for. Zero hours/days means "don't fetch that section"."""

    units: Units
    hourly_hours: int = 0
    daily_days: int = 0


@dataclass(frozen=True, slots=True)
class Forecast:
    current: CurrentWeather
    hourly: tuple[HourlyForecast, ...] = ()
    daily: tuple[DailyForecast, ...] = ()


@dataclass(frozen=True, slots=True)
class WeatherReport:
    """Everything a front end needs to display the weather for one place."""

    location: Location
    forecast: Forecast


def make_location(
    latitude: float,
    longitude: float,
    *,
    city: str | None = None,
    region: str | None = None,
    country: str | None = None,
) -> Location:
    """Validated constructor for ``Location``.

    Raises:
        ValueError: coordinates are out of range.
    """
    if not -90 <= latitude <= 90:
        raise ValueError(f"latitude must be between -90 and 90, got {latitude}")
    if not -180 <= longitude <= 180:
        raise ValueError(f"longitude must be between -180 and 180, got {longitude}")
    return Location(latitude, longitude, city=city, region=region, country=country)


def location_display_name(location: Location) -> str:
    """``"City, Region, CC"`` when known, otherwise the coordinates."""
    # Skip a region that just repeats the city (e.g. "Tokyo, Tokyo, JP").
    region = location.region if location.region != location.city else None
    parts = [part for part in (location.city, region, location.country) if part]
    if parts:
        return ", ".join(parts)
    return f"{location.latitude:.4f}, {location.longitude:.4f}"
