"""Entry point for the ``desk-rain`` command."""

import argparse
import io
import logging
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from rich.console import Console

from desk_rain import __version__
from desk_rain.cli.render import render_json, render_text
from desk_rain.cli.render_rich import build_rich_report
from desk_rain.cli.settings import DAILY_FORECAST_DAYS, HOURLY_FORECAST_HOURS, resolve_settings
from desk_rain.core.config import OutputFormat, load_config, write_config_template
from desk_rain.core.errors import DeskRainError
from desk_rain.core.http import create_http_client
from desk_rain.core.location import resolve_location_source
from desk_rain.core.models import Units, WeatherReport
from desk_rain.core.paths import default_cache_dir, default_config_path
from desk_rain.core.service import get_report
from desk_rain.core.weather_client import fetch_forecast
from desk_rain.core.wiring import build_fetch_json

EXIT_OK = 0
EXIT_FAILURE = 1
# argparse itself exits with 2 on usage errors.

logger = logging.getLogger(__name__)


# --- Argument parsing -----------------------------------------------------------------------


def _bounded_float(minimum: float, maximum: float, name: str):
    def parse(text: str) -> float:
        try:
            value = float(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{name} must be a number, got {text!r}") from None
        if not minimum <= value <= maximum:
            raise argparse.ArgumentTypeError(f"{name} must be between {minimum} and {maximum}")
        return value

    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="desk-rain",
        description=(
            "Show the weather. Your location is detected from your IP address unless you "
            "pass --city or --lat/--lon, or set one in the config file. "
            "Weather data by Open-Meteo.com."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    # Every option defaults to None ("not given") so the config file can fill it in.
    location = parser.add_argument_group("location")
    location.add_argument("--city", help='place name to look up, e.g. "London" or "Denver"')
    location.add_argument("--lat", type=_bounded_float(-90, 90, "latitude"), metavar="LATITUDE")
    location.add_argument("--lon", type=_bounded_float(-180, 180, "longitude"), metavar="LONGITUDE")

    display = parser.add_argument_group("display")
    display.add_argument(
        "--units", type=Units, choices=list(Units), help="measurement system (default: imperial)"
    )
    display.add_argument(
        "--hourly",
        action=argparse.BooleanOptionalAction,
        help=f"also show the next {HOURLY_FORECAST_HOURS} hours",
    )
    display.add_argument(
        "--daily",
        action=argparse.BooleanOptionalAction,
        help=f"also show the next {DAILY_FORECAST_DAYS} days",
    )
    output = display.add_mutually_exclusive_group()
    output.add_argument(
        "--json",
        dest="output_format",
        action="store_const",
        const=OutputFormat.JSON,
        help="print machine-readable JSON",
    )
    output.add_argument(
        "--plain",
        dest="output_format",
        action="store_const",
        const=OutputFormat.PLAIN,
        help="plain text even on an interactive terminal",
    )

    general = parser.add_argument_group("general")
    general.add_argument("--refresh", action="store_true", help="ignore cached data for this run")
    general.add_argument("--config", type=Path, metavar="PATH", help="use this config file")
    general.add_argument("-v", "--verbose", action="store_true", help="log requests and caching")

    commands = parser.add_subparsers(dest="command", title="commands")
    config_command = commands.add_parser("config", help="show or create the config file")
    config_actions = config_command.add_subparsers(dest="config_action", required=True)
    config_actions.add_parser("path", help="print where the config file lives")
    init = config_actions.add_parser("init", help="write a commented starter config file")
    init.add_argument("--force", action="store_true", help="overwrite an existing file")
    return parser


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    if (args.lat is None) != (args.lon is None):
        parser.error("--lat and --lon must be used together")
    if args.city is not None:
        args.city = args.city.strip()
        if not args.city:
            parser.error("--city must not be empty")
    return args


# --- Commands -------------------------------------------------------------------------------


def run_weather(args: argparse.Namespace) -> int:
    config_path = args.config or default_config_path()
    logger.debug("config file: %s", config_path)
    settings = resolve_settings(args, load_config(config_path))

    with create_http_client() as http_client:
        # Wiring happens here and only here: build the layered fetcher (HTTP -> retry ->
        # cache) and bind it into the I/O functions.
        fetch_json = build_fetch_json(
            http_client, cache_dir=default_cache_dir(), read_cached=not settings.refresh
        )
        report = get_report(
            locate=resolve_location_source(
                fetch_json,
                city=settings.city,
                latitude=settings.latitude,
                longitude=settings.longitude,
            ),
            fetch_forecast=partial(fetch_forecast, fetch_json),
            query=settings.query,
        )

    _print_report(report, settings.output_format)
    return EXIT_OK


def run_config(args: argparse.Namespace) -> int:
    path = args.config or default_config_path()
    if args.config_action == "init":
        write_config_template(path, overwrite=args.force)
        print(f"Wrote {path}")
    else:
        print(path)
    return EXIT_OK


def _print_report(report: WeatherReport, output_format: OutputFormat) -> None:
    if output_format is OutputFormat.JSON:
        print(render_json(report))
    elif output_format is OutputFormat.PLAIN or not sys.stdout.isatty():
        print(render_text(report))
    else:  # AUTO on an interactive terminal. Rich handles NO_COLOR and width itself.
        Console(highlight=False).print(build_rich_report(report))


# --- Process plumbing -----------------------------------------------------------------------


def _use_utf8_output() -> None:
    # On Windows, redirected/piped output defaults to the ANSI code page (e.g. cp1252), which
    # can't encode many place names ("Łódź") and would crash. Interactive consoles are already
    # UTF-8, so this only changes behaviour for pipes and files.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


@contextmanager
def _verbose_logging(enabled: bool) -> Iterator[None]:
    """Send this package's debug logs to stderr for the duration of one run.

    Scoped (added, then removed) rather than global, so repeated ``main()`` calls in tests
    don't stack handlers or write to a stale stream.
    """
    if not enabled:
        yield
        return
    package_logger = logging.getLogger("desk_rain")
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("desk-rain: %(message)s"))
    previous_level = package_logger.level
    package_logger.addHandler(handler)
    package_logger.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        package_logger.removeHandler(handler)
        package_logger.setLevel(previous_level)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code.

    ``argv`` is injectable so tests can call ``main`` directly instead of spawning a process.
    """
    _use_utf8_output()
    args = parse_args(argv)
    command = run_config if args.command == "config" else run_weather
    with _verbose_logging(args.verbose):
        try:
            return command(args)
        except DeskRainError as exc:
            print(f"desk-rain: {exc}", file=sys.stderr)
            return EXIT_FAILURE


if __name__ == "__main__":
    raise SystemExit(main())
