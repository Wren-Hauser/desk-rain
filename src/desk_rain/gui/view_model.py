"""What the weather card shows, derived purely from state. No Qt here, so it's trivially
testable. Text is pre-formatted; the painter only lays it out."""

from dataclasses import dataclass
from datetime import timedelta

from desk_rain.core.formatting import (
    describe_current_wind,
    format_clock_time,
    format_degrees,
    format_hour,
    format_temperature,
)
from desk_rain.core.models import (
    Forecast,
    HourlyForecast,
    Location,
    WeatherReport,
    location_display_name,
)
from desk_rain.core.wmo_codes import describe_weather_code
from desk_rain.gui.icons import icon_name
from desk_rain.gui.scene import IDLE_SCENE, SceneSpec, scene_for

PLACEHOLDER = "--"
HOURS_SHOWN = 12
DAYS_SHOWN = 5


@dataclass(frozen=True, slots=True)
class ViewState:
    report: WeatherReport | None = None
    busy: bool = False
    error: str | None = None
    # A place picked by search or from saved places; None means the default location (config
    # file, else IP address).
    searched_location: Location | None = None


@dataclass(frozen=True, slots=True)
class HourPoint:
    label: str  # "3 PM"
    temperature: float  # for plotting
    temperature_text: str  # "49°"
    precipitation_probability: int | None


@dataclass(frozen=True, slots=True)
class DaySummary:
    label: str  # "Today", "Tue"
    icon_name: str
    high: str
    low: str
    precipitation_probability: int | None


@dataclass(frozen=True, slots=True)
class ViewModel:
    scene: SceneSpec
    # At rest
    temperature: str  # "49°"
    condition: str
    location: str
    high_low: str  # "H 52°  L 38°"
    feels_like: str
    # In the hover view
    details: str  # "Humidity 63% · Wind 7 mph W"
    hourly: tuple[HourPoint, ...]
    daily: tuple[DaySummary, ...]
    # Status and chrome
    updated: str
    status: str
    status_is_error: bool
    busy: bool
    tray_text: str  # fits a tray icon: "49°"
    summary: str  # one line for the tray tooltip and screen readers


def to_view_model(state: ViewState) -> ViewModel:
    status, status_is_error = status_line(state)
    report = state.report
    if report is None:
        return ViewModel(
            scene=IDLE_SCENE,
            temperature=PLACEHOLDER,
            condition="",
            location="",
            high_low="",
            feels_like="",
            details="",
            hourly=(),
            daily=(),
            updated="",
            status=status or "Waiting for weather…",
            status_is_error=status_is_error,
            busy=state.busy,
            tray_text=PLACEHOLDER,
            summary="desk-rain: no weather yet",
        )

    forecast = report.forecast
    current, units = forecast.current, forecast.current.units
    today = forecast.daily[0] if forecast.daily else None
    condition = describe_weather_code(current.weather_code)
    location = location_display_name(report.location)
    return ViewModel(
        scene=scene_for(current, today),
        temperature=format_degrees(current.temperature),
        condition=condition,
        location=location,
        high_low=(
            f"H {format_degrees(today.temperature_max)}  L {format_degrees(today.temperature_min)}"
            if today
            else ""
        ),
        feels_like=f"Feels like {format_degrees(current.apparent_temperature)}",
        details=f"Humidity {current.relative_humidity}% · {describe_current_wind(current)}",
        hourly=tuple(
            HourPoint(
                label="Now" if index == 0 else format_hour(hour.time),
                temperature=hour.temperature,
                temperature_text=format_degrees(hour.temperature),
                precipitation_probability=hour.precipitation_probability,
            )
            for index, hour in enumerate(hours_from_now(forecast)[:HOURS_SHOWN])
        ),
        daily=tuple(
            DaySummary(
                label="Today" if index == 0 else f"{day.day:%a}",
                icon_name=icon_name(day.weather_code, is_day=True),
                high=format_degrees(day.temperature_max),
                low=format_degrees(day.temperature_min),
                precipitation_probability=day.precipitation_probability_max,
            )
            for index, day in enumerate(forecast.daily[:DAYS_SHOWN])
        ),
        updated=f"Updated {format_clock_time(current.observed_at, with_zone=True)}",
        status=status,
        status_is_error=status_is_error,
        busy=state.busy,
        tray_text=format_degrees(current.temperature),
        summary=f"{format_temperature(current.temperature, units)} {condition}, {location}",
    )


def hours_from_now(forecast: Forecast) -> tuple[HourlyForecast, ...]:
    """Pure: the hourly forecast from the current hour on. The desktop app fetches whole days
    (for the detail window), which start at midnight."""
    now = forecast.current.observed_at
    return tuple(hour for hour in forecast.hourly if hour.time + timedelta(hours=1) > now)


def status_line(state: ViewState) -> tuple[str, bool]:
    """Pure: (status text, is it an error?). Errors keep the last report on show."""
    if state.error and state.report is not None:
        return f"{state.error} Showing the last update.", True
    if state.error:
        return state.error, True
    return "", False
