"""Merges command-line flags with the config file into the settings for one run. Pure."""

import argparse
from dataclasses import dataclass

from desk_rain.core.config import Config, OutputFormat
from desk_rain.core.models import ForecastQuery, Units

HOURLY_FORECAST_HOURS = 12
DAILY_FORECAST_DAYS = 7


@dataclass(frozen=True, slots=True)
class Settings:
    city: str | None
    latitude: float | None
    longitude: float | None
    query: ForecastQuery
    output_format: OutputFormat
    refresh: bool


def resolve_settings(args: argparse.Namespace, config: Config) -> Settings:
    """Precedence: command-line flags > config file > built-in defaults.

    Location is taken as a whole: any location flag on the command line replaces the config
    file's location entirely, so `--city` isn't silently overridden by configured coordinates.
    """
    cli_gives_location = args.city is not None or args.lat is not None
    if cli_gives_location:
        city, latitude, longitude = args.city, args.lat, args.lon
    else:
        city, latitude, longitude = config.city, config.latitude, config.longitude

    show_hourly = _first_set(args.hourly, config.hourly, default=False)
    show_daily = _first_set(args.daily, config.daily, default=False)

    return Settings(
        city=city,
        latitude=latitude,
        longitude=longitude,
        query=ForecastQuery(
            units=_first_set(args.units, config.units, default=Units.IMPERIAL),
            hourly_hours=HOURLY_FORECAST_HOURS if show_hourly else 0,
            daily_days=DAILY_FORECAST_DAYS if show_daily else 0,
        ),
        output_format=_first_set(
            args.output_format, config.output_format, default=OutputFormat.AUTO
        ),
        refresh=args.refresh,
    )


def _first_set[T](*values: T | None, default: T) -> T:
    return next((value for value in values if value is not None), default)
