"""What the detail window shows, derived purely from state and the selected day. No Qt, like
``view_model``: text is pre-formatted, so the window only places it.

Each detail tile is built by one small function in ``TILE_BUILDERS``. To add a metric, write a
builder and list it there.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean

from desk_rain.core.compass import degrees_to_compass
from desk_rain.core.formatting import (
    describe_us_aqi,
    describe_uv_index,
    format_clock_time,
    format_degrees,
    format_duration,
    format_hour,
    format_precipitation,
    format_pressure,
    format_snowfall,
    format_visibility,
    format_wind_speed,
)
from desk_rain.core.models import (
    AirQualityReading,
    CurrentWeather,
    DailyForecast,
    HourlyForecast,
    Units,
    WeatherReport,
    location_display_name,
)
from desk_rain.core.wmo_codes import describe_weather_code
from desk_rain.gui.cloud_scene import CloudsView, clouds_view
from desk_rain.gui.icons import icon_name
from desk_rain.gui.scene import IDLE_SCENE, Rgb, SceneSpec, scene_for, scene_for_day
from desk_rain.gui.view_model import ViewState, status_line

DAYS_FETCHED = 7
NO_VALUE = "—"
PRESSURE_TREND_HPA = 1.0  # a smaller change over a few hours reads as steady
PRESSURE_TREND_HOURS = 3
# The top of the rain bars, unless a wetter hour needs more room (precipitation units).
MIN_PRECIPITATION_SCALE = {Units.IMPERIAL: 0.1, Units.METRIC: 2.5}

# Meter colours, from harmless to harmful.
_GREEN, _YELLOW, _ORANGE = (110, 205, 125), (240, 210, 80), (245, 150, 60)
_RED, _PURPLE, _MAROON = (230, 80, 70), (170, 100, 220), (150, 50, 80)
_NEUTRAL: Rgb = (150, 200, 255)
_UV_COLOURS = {"Low": _GREEN, "Moderate": _YELLOW, "High": _ORANGE, "Very high": _RED}
_AQI_COLOURS = {
    "Good": _GREEN,
    "Moderate": _YELLOW,
    "Unhealthy for sensitive groups": _ORANGE,
    "Unhealthy": _RED,
    "Very unhealthy": _PURPLE,
}
UV_SCALE_TOP = 11  # "extreme" starts here
AQI_SCALE_TOP = 300


@dataclass(frozen=True, slots=True)
class DayTab:
    label: str  # "Today", "Tue 29"
    icon_name: str
    high: str
    low: str
    precipitation: str  # "65%", or "" when there's no chance given


@dataclass(frozen=True, slots=True)
class ChartHour:
    label: str  # "3 PM"
    temperature: float
    temperature_text: str
    precipitation: float  # amount during the hour; 0 when unknown
    precipitation_probability: int | None
    is_now: bool


@dataclass(frozen=True, slots=True)
class Tile:
    title: str
    value: str
    caption: str = ""
    meter: float | None = None  # 0..1: a scale bar under the value, None for no bar
    meter_colour: Rgb = _NEUTRAL


@dataclass(frozen=True, slots=True)
class DetailViewModel:
    window_title: str
    # Banner
    scene: SceneSpec
    location: str
    when: str  # "Now", or "Tuesday, December 29"
    updated: str  # "Updated 2:15 PM MST"
    temperature: str  # now for today, the high for later days
    condition: str
    summary: str  # "Feels like 36°  ·  H 48°  L 22°"
    # Days, the chart and the tiles are all for ``days[selected_day]``.
    days: tuple[DayTab, ...]
    selected_day: int
    chart_caption: str
    hours: tuple[ChartHour, ...]
    precipitation_scale: float
    clouds: CloudsView
    tiles: tuple[Tile, ...]
    # Status
    status: str
    status_is_error: bool
    busy: bool


@dataclass(frozen=True, slots=True)
class DayData:
    """Everything known about one day, the input of every tile builder."""

    day: DailyForecast
    hours: tuple[HourlyForecast, ...]
    air: tuple[AirQualityReading, ...]
    units: Units
    # Only for today:
    current: CurrentWeather | None = None
    current_air: AirQualityReading | None = None


def to_detail_view_model(state: ViewState, selected: date | None) -> DetailViewModel:
    """``selected`` is the day to show; today when None or no longer in the forecast."""
    status, status_is_error = status_line(state)
    report = state.report
    if report is None or not report.forecast.daily:
        return DetailViewModel(
            window_title="desk-rain",
            scene=IDLE_SCENE,
            location="",
            when="",
            updated="",
            temperature=NO_VALUE,
            condition="",
            summary="",
            days=(),
            selected_day=0,
            chart_caption="",
            hours=(),
            precipitation_scale=1.0,
            clouds=CloudsView(),
            tiles=(),
            status=status or "Waiting for weather…",
            status_is_error=status_is_error,
            busy=state.busy,
        )

    forecast = report.forecast
    current, units = forecast.current, forecast.current.units
    index = selected_index(forecast.daily, selected)
    data = day_data(report, index)
    day = data.day
    location = location_display_name(report.location)
    high_low = f"H {format_degrees(day.temperature_max)}  L {format_degrees(day.temperature_min)}"

    if data.current is not None:
        banner = (
            scene_for(current, day),
            "Now",
            format_degrees(current.temperature),
            describe_weather_code(current.weather_code),
            f"Feels like {format_degrees(current.apparent_temperature)}  ·  {high_low}",
        )
    else:
        chance = day.precipitation_probability_max
        rain = f"  ·  {chance}% chance of precipitation" if chance else ""
        banner = (
            scene_for_day(day, units, data.hours),
            f"{day.day:%A, %B} {day.day.day}",
            format_degrees(day.temperature_max),
            describe_weather_code(day.weather_code),
            high_low + rain,
        )
    scene, when, temperature, condition, summary = banner

    return DetailViewModel(
        window_title=f"desk-rain · {location}",
        scene=scene,
        location=location,
        when=when,
        updated=f"Updated {format_clock_time(current.observed_at, with_zone=True)}",
        temperature=temperature,
        condition=condition,
        summary=summary,
        days=tuple(_day_tab(index, daily) for index, daily in enumerate(forecast.daily)),
        selected_day=index,
        chart_caption=_chart_caption(data),
        hours=tuple(_chart_hour(hour, current) for hour in data.hours),
        precipitation_scale=max(
            [MIN_PRECIPITATION_SCALE[units], *(hour.precipitation or 0 for hour in data.hours)]
        ),
        clouds=clouds_view(
            data.hours, day, units, now=data.current.observed_at if data.current else None
        ),
        tiles=tuple(build(data) for build in TILE_BUILDERS),
        status=status,
        status_is_error=status_is_error,
        busy=state.busy,
    )


def selected_index(days: tuple[DailyForecast, ...], selected: date | None) -> int:
    """Pure: the position of ``selected`` in ``days``, or 0 (today) when it isn't there, for
    example after midnight has moved the forecast on."""
    return next((index for index, day in enumerate(days) if day.day == selected), 0)


def day_data(report: WeatherReport, index: int) -> DayData:
    """Pure: the forecast and air quality for ``report``'s day number ``index``."""
    forecast = report.forecast
    day = forecast.daily[index]
    air = report.air_quality
    is_today = index == 0
    return DayData(
        day=day,
        hours=tuple(hour for hour in forecast.hourly if hour.time.date() == day.day),
        air=tuple(r for r in air.hourly if r.time.date() == day.day) if air else (),
        units=forecast.current.units,
        current=forecast.current if is_today else None,
        current_air=air.current if air and is_today else None,
    )


def _day_tab(index: int, day: DailyForecast) -> DayTab:
    chance = day.precipitation_probability_max
    return DayTab(
        label="Today" if index == 0 else f"{day.day:%a} {day.day.day}",
        icon_name=icon_name(day.weather_code, is_day=True),
        high=format_degrees(day.temperature_max),
        low=format_degrees(day.temperature_min),
        precipitation=f"{chance}%" if chance else "",  # nothing for no chance
    )


def _chart_hour(hour: HourlyForecast, current: CurrentWeather) -> ChartHour:
    now = current.observed_at
    return ChartHour(
        label=format_hour(hour.time),
        temperature=hour.temperature,
        temperature_text=format_degrees(hour.temperature),
        precipitation=hour.precipitation or 0.0,
        precipitation_probability=hour.precipitation_probability,
        is_now=hour.time <= now < hour.time + timedelta(hours=1),
    )


def _chart_caption(data: DayData) -> str:
    if not data.hours:
        return "No hourly forecast for this day."
    temperatures = [hour.temperature for hour in data.hours]
    span = f"{format_degrees(min(temperatures))} to {format_degrees(max(temperatures))}"
    total = _precipitation_total(data)
    if not total:
        return f"{span}, dry"
    return f"{span}, {format_precipitation(total, data.units)} of precipitation"


# --- Tiles --------------------------------------------------------------------------------------


def _present(values) -> list:
    return [value for value in values if value is not None]


def _precipitation_total(data: DayData) -> float:
    if data.day.precipitation_sum is not None:
        return data.day.precipitation_sum
    return sum(_present(hour.precipitation for hour in data.hours))


def feels_like_tile(data: DayData) -> Tile:
    day, current = data.day, data.current
    low, high = day.apparent_temperature_min, day.apparent_temperature_max
    if current is not None:
        has_range = low is not None and high is not None
        span = f"Today {format_degrees(low)} to {format_degrees(high)}" if has_range else ""
        actual = f"Actually {format_degrees(current.temperature)}"
        return Tile(
            "Feels like",
            format_degrees(current.apparent_temperature),
            "  ·  ".join(part for part in (actual, span) if part),
        )
    if high is None:
        return Tile("Feels like", NO_VALUE)
    caption = f"At the warmest · {format_degrees(low)} at the coldest" if low is not None else ""
    return Tile("Feels like", format_degrees(high), caption)


def precipitation_tile(data: DayData) -> Tile:
    day, units = data.day, data.units
    total = _precipitation_total(data)
    parts = []
    if day.precipitation_probability_max:
        parts.append(f"{day.precipitation_probability_max}% chance")
    if day.rain_sum:
        parts.append(f"rain {format_precipitation(day.rain_sum, units)}")
    if day.snowfall_sum:
        parts.append(f"snow {format_snowfall(day.snowfall_sum, units)}")
    if day.precipitation_hours:
        parts.append(f"over {round(day.precipitation_hours)} h")
    caption = " · ".join(parts) if parts else "None expected"
    return Tile(
        "Precipitation", format_precipitation(total, units), caption[:1].upper() + caption[1:]
    )


def wind_tile(data: DayData) -> Tile:
    day, current, units = data.day, data.current, data.units

    def described(speed: float, direction: int | None) -> str:
        if round(speed) == 0:
            return "Calm"
        compass = f" {degrees_to_compass(direction)}" if direction is not None else ""
        return f"{format_wind_speed(speed, units)}{compass}"

    gusts = current.wind_gusts if current is not None else day.wind_gusts_max
    gust_text = f"Gusts {format_wind_speed(gusts, units)}" if gusts is not None else ""
    if current is not None:
        top = (
            f"up to {format_wind_speed(day.wind_speed_max, units)} today"
            if day.wind_speed_max is not None
            else ""
        )
        caption = " · ".join(part for part in (gust_text, top) if part)
        return Tile("Wind", described(current.wind_speed, current.wind_direction_degrees), caption)
    if day.wind_speed_max is None:
        return Tile("Wind", NO_VALUE)
    caption = " · ".join(part for part in ("Strongest", gust_text.lower()) if part)
    return Tile("Wind", described(day.wind_speed_max, day.wind_direction_dominant), caption)


def humidity_tile(data: DayData) -> Tile:
    current = data.current
    dew_points = _present(hour.dew_point for hour in data.hours)
    if current is not None:
        dew_point = current.dew_point
        caption = f"Dew point {format_degrees(dew_point)}" if dew_point is not None else ""
        humidity = current.relative_humidity
        return Tile("Humidity", f"{humidity}%", caption, meter=humidity / 100)
    humidities = _present(hour.relative_humidity for hour in data.hours)
    if not humidities:
        return Tile("Humidity", NO_VALUE)
    average = round(fmean(humidities))
    caption = "Average"
    if dew_points:
        caption += (
            f" · dew point {format_degrees(min(dew_points))} to {format_degrees(max(dew_points))}"
        )
    return Tile("Humidity", f"{average}%", caption, meter=average / 100)


def pressure_trend(before: float, after: float) -> str:
    """Pure: how pressure is changing. Falling pressure tends to bring unsettled weather."""
    change = after - before
    if abs(change) < PRESSURE_TREND_HPA:
        return "Steady"
    return "Rising" if change > 0 else "Falling"


def pressure_tile(data: DayData) -> Tile:
    current, units = data.current, data.units
    readings = [(hour.time, hour.pressure) for hour in data.hours if hour.pressure is not None]
    if current is not None and current.pressure is not None:
        # Compare the next few hours with now: where it's heading is what matters.
        ahead = [
            pressure
            for time, pressure in readings
            if time > current.observed_at
            and time <= current.observed_at + timedelta(hours=PRESSURE_TREND_HOURS)
        ]
        caption = ""
        if ahead:
            trend = pressure_trend(current.pressure, ahead[-1])
            caption = f"{trend} over the next {PRESSURE_TREND_HOURS} hours"
        return Tile("Pressure", format_pressure(current.pressure, units), caption)
    if not readings:
        return Tile("Pressure", NO_VALUE)
    pressures = [pressure for _, pressure in readings]
    trend = pressure_trend(pressures[0], pressures[-1])
    caption = f"Average · {trend.lower()} through the day"
    return Tile("Pressure", format_pressure(fmean(pressures), units), caption)


def uv_tile(data: DayData) -> Tile:
    day, current = data.day, data.current
    peak = day.uv_index_max
    if peak is None:
        peak = max(_present(hour.uv_index for hour in data.hours), default=None)
    now = current.uv_index if current is not None else None
    shown = now if now is not None else peak
    if shown is None:
        return Tile("UV index", NO_VALUE)
    category = describe_uv_index(shown)
    if now is not None and peak is not None:
        caption = f"{category} now · peak {round(peak)} ({describe_uv_index(peak).lower()})"
    else:
        caption = f"{category} at its peak"
    return Tile(
        "UV index",
        str(round(shown)),
        caption,
        meter=min(1.0, shown / UV_SCALE_TOP),
        meter_colour=_UV_COLOURS.get(category, _PURPLE),
    )


def air_quality_tile(data: DayData) -> Tile:
    title = "Air quality (US AQI)"
    reading = data.current_air
    if reading is not None and reading.us_aqi is not None:
        aqi, when = reading.us_aqi, "now"
        details = f" · PM2.5 {reading.pm2_5:.0f} µg/m³" if reading.pm2_5 is not None else ""
    else:
        hourly = _present(r.us_aqi for r in data.air)
        if not hourly:
            missing = "Unavailable" if data.current is not None else "No forecast this far ahead"
            return Tile(title, NO_VALUE, missing)
        aqi, when, details = max(hourly), "at its worst", ""
    category = describe_us_aqi(aqi)
    return Tile(
        title,
        str(aqi),
        f"{category} {when}{details}",
        meter=min(1.0, aqi / AQI_SCALE_TOP),
        meter_colour=_AQI_COLOURS.get(category, _MAROON),
    )


def visibility_tile(data: DayData) -> Tile:
    current, units = data.current, data.units
    lowest = min(_present(hour.visibility for hour in data.hours), default=None)
    if current is not None and current.visibility is not None:
        now, caption = format_visibility(current.visibility, units), ""
        if lowest is not None and format_visibility(lowest, units) != now:
            caption = f"Down to {format_visibility(lowest, units)} today"
        return Tile("Visibility", now, caption)
    if lowest is None:
        return Tile("Visibility", NO_VALUE)
    return Tile("Visibility", format_visibility(lowest, units), "At the haziest")


def cloud_cover_tile(data: DayData) -> Tile:
    current = data.current
    covers = _present(hour.cloud_cover for hour in data.hours)
    average = round(fmean(covers)) if covers else None
    if current is not None and current.cloud_cover is not None:
        caption = f"Average {average}% today" if average is not None else ""
        cover = current.cloud_cover
        return Tile("Cloud cover", f"{cover}%", caption, meter=cover / 100)
    if average is None:
        return Tile("Cloud cover", NO_VALUE)
    return Tile("Cloud cover", f"{average}%", "Average", meter=average / 100)


def daylight_tile(data: DayData) -> Tile:
    day = data.day
    if day.sunrise is None or day.sunset is None:
        return Tile("Daylight", NO_VALUE, "No sunrise or sunset today (polar day or night)")
    daylight = day.daylight if day.daylight is not None else day.sunset - day.sunrise
    parts = [f"↑ {format_clock_time(day.sunrise)}", f"↓ {format_clock_time(day.sunset)}"]
    if day.sunshine is not None:
        parts.append(f"{format_duration(day.sunshine)} of sunshine")
    return Tile("Daylight", format_duration(daylight), " · ".join(parts))


TILE_BUILDERS: tuple[Callable[[DayData], Tile], ...] = (
    feels_like_tile,
    precipitation_tile,
    wind_tile,
    humidity_tile,
    pressure_tile,
    uv_tile,
    air_quality_tile,
    visibility_tile,
    cloud_cover_tile,
    daylight_tile,
)
