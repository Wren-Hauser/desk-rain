"""What the main window shows, derived purely from state. No Qt here, so it's trivially testable."""

from dataclasses import dataclass

from desk_rain.core.formatting import (
    describe_current_wind,
    format_clock_time,
    format_precipitation,
    format_temperature,
)
from desk_rain.core.models import Location, WeatherReport, location_display_name
from desk_rain.core.wmo_codes import describe_weather_code
from desk_rain.gui.icons import UNKNOWN_ICON, icon_name

PLACEHOLDER = "--"


@dataclass(frozen=True, slots=True)
class ViewState:
    report: WeatherReport | None = None
    busy: bool = False
    error: str | None = None
    # A place picked in the search box; None means the default (config file, else IP address).
    searched_location: Location | None = None


@dataclass(frozen=True, slots=True)
class ViewModel:
    icon_name: str
    temperature: str
    condition: str
    feels_like: str
    location: str
    details: str
    updated: str
    status: str
    status_is_error: bool
    busy: bool
    can_return_to_my_location: bool


def to_view_model(state: ViewState) -> ViewModel:
    status, status_is_error = _status(state)
    common = {
        "status": status,
        "status_is_error": status_is_error,
        "busy": state.busy,
        "can_return_to_my_location": state.searched_location is not None and not state.busy,
    }
    if state.report is None:
        return ViewModel(
            icon_name=UNKNOWN_ICON,
            temperature=PLACEHOLDER,
            condition="",
            feels_like="",
            location="",
            details="",
            updated="",
            **common,
        )

    current, units = state.report.forecast.current, state.report.forecast.current.units
    return ViewModel(
        icon_name=icon_name(current.weather_code, current.is_day),
        temperature=format_temperature(current.temperature, units),
        condition=describe_weather_code(current.weather_code),
        feels_like=f"Feels like {format_temperature(current.apparent_temperature, units)}",
        location=location_display_name(state.report.location),
        details=(
            f"Humidity {current.relative_humidity}% · {describe_current_wind(current)} · "
            f"Precip {format_precipitation(current.precipitation, units)}"
        ),
        updated=f"Updated {format_clock_time(current.observed_at, with_zone=True)}",
        **common,
    )


def _status(state: ViewState) -> tuple[str, bool]:
    if state.busy:
        return "Updating…", False
    if state.error and state.report is not None:
        return f"{state.error} Showing the last update.", True
    if state.error:
        return state.error, True
    return "", False
