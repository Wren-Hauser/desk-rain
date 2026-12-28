"""Entry point for the ``desk-rain`` command."""

import argparse
import io
import sys
from collections.abc import Sequence
from functools import partial

from desk_rain import __version__
from desk_rain.cli.render import render_json, render_text
from desk_rain.core.errors import DeskRainError
from desk_rain.core.http import create_http_client
from desk_rain.core.location import resolve_location_source
from desk_rain.core.models import Units
from desk_rain.core.service import get_current_report
from desk_rain.core.weather_client import fetch_current_weather

EXIT_OK = 0
EXIT_FAILURE = 1
# argparse itself exits with 2 on usage errors.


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
            "Show the current weather. Your location is detected from your IP address "
            "unless you pass --city or --lat/--lon. Weather data by Open-Meteo.com."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--city", help='place name to look up, e.g. "London" or "Denver"')
    parser.add_argument("--lat", type=_bounded_float(-90, 90, "latitude"), metavar="LATITUDE")
    parser.add_argument("--lon", type=_bounded_float(-180, 180, "longitude"), metavar="LONGITUDE")
    parser.add_argument(
        "--units",
        type=Units,
        choices=list(Units),
        default=Units.IMPERIAL,
        help="measurement system (default: imperial)",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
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


def _use_utf8_output() -> None:
    # On Windows, redirected/piped output defaults to the ANSI code page (e.g. cp1252), which
    # can't encode many place names ("Łódź") and would crash. Interactive consoles are already
    # UTF-8, so this only changes behaviour for pipes and files.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code.

    ``argv`` is injectable so tests can call ``main`` directly instead of spawning a process.
    """
    _use_utf8_output()
    args = parse_args(argv)
    try:
        with create_http_client() as http_client:
            # Wiring happens here and only here: bind the shared client into the I/O functions.
            report = get_current_report(
                locate=resolve_location_source(
                    http_client, city=args.city, latitude=args.lat, longitude=args.lon
                ),
                fetch_weather=partial(fetch_current_weather, http_client),
                units=args.units,
            )
    except DeskRainError as exc:
        print(f"desk-rain: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(render_json(report) if args.json else render_text(report))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
