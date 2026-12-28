"""Rich (interactive terminal) rendering. Builds renderables only; printing is the caller's job."""

from rich import box
from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from desk_rain.cli.render import ForecastTable, forecast_tables
from desk_rain.core.formatting import (
    describe_current_wind,
    format_clock_time,
    format_precipitation,
    format_temperature,
)
from desk_rain.core.models import WeatherReport, location_display_name
from desk_rain.core.wmo_codes import describe_weather_code


def build_rich_report(report: WeatherReport) -> RenderableType:
    tables = [_rich_table(table) for table in forecast_tables(report)]
    spacer = [Text()] if tables else []  # blank line between current block and first table
    return Group(_current_block(report), *spacer, *tables)


def _current_block(report: WeatherReport) -> RenderableType:
    current = report.forecast.current
    temperature = format_temperature(current.temperature, current.units)
    feels_like = format_temperature(current.apparent_temperature, current.units)
    precipitation = format_precipitation(current.precipitation, current.units)
    return Group(
        Text(location_display_name(report.location), style="bold"),
        Text.assemble(
            (temperature, "bold cyan"),
            f"  {describe_weather_code(current.weather_code)}",
            (f"  (feels like {feels_like})", "dim"),
        ),
        Text(
            f"Humidity {current.relative_humidity}% · {describe_current_wind(current)} · "
            f"Precip {precipitation}"
        ),
        Text(f"Updated {format_clock_time(current.observed_at, with_zone=True)}", style="dim"),
    )


def _rich_table(table: ForecastTable) -> Table:
    rich_table = Table(
        title=table.title, title_justify="left", title_style="bold", box=box.SIMPLE_HEAD
    )
    text_columns = {0, len(table.headers) - 1}  # same alignment rule as the plain renderer
    for index, header in enumerate(table.headers):
        is_text = index in text_columns
        rich_table.add_column(header, justify="left" if is_text else "right", no_wrap=not is_text)
    for row in table.rows:
        rich_table.add_row(*row)
    return rich_table
