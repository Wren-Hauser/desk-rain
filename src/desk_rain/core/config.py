"""User configuration: a hand-edited TOML file.

Every field is optional; ``None`` means "not set", so callers can layer
command-line flags > config file > built-in defaults.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from desk_rain.core.errors import ConfigError
from desk_rain.core.models import Units, make_location


class OutputFormat(StrEnum):
    AUTO = "auto"  # rich tables on an interactive terminal, plain text otherwise
    PLAIN = "plain"
    JSON = "json"


@dataclass(frozen=True, slots=True)
class Config:
    city: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    units: Units | None = None
    output_format: OutputFormat | None = None
    hourly: bool | None = None
    daily: bool | None = None


CONFIG_TEMPLATE = """\
# desk-rain configuration. Uncomment a setting to use it.
# Command-line flags always override these values.

[location]
# Leave all of these unset to detect your location from your IP address.
# Coordinates win over city when both are set.
# city = "Denver"
# latitude = 39.7392
# longitude = -104.9903

[display]
# units = "imperial"   # "imperial" or "metric"
# format = "auto"      # "auto" (tables on a terminal), "plain" or "json"
# hourly = false       # also show the next 12 hours
# daily = false        # also show the next 7 days
"""

# (table, key) -> expected Python type(s); used both to reject typos and to type-check values.
_SCHEMA: dict[str, dict[str, tuple[type, ...]]] = {
    "location": {"city": (str,), "latitude": (int, float), "longitude": (int, float)},
    "display": {"units": (str,), "format": (str,), "hourly": (bool,), "daily": (bool,)},
}


def load_config(path: Path) -> Config:
    """Read the config file; a missing file means "no settings".

    Raises:
        ConfigError: the file can't be read or is invalid.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Config()
    except OSError as exc:
        raise ConfigError(f"Could not read config file {path}: {exc.strerror}.") from exc
    return parse_config(text, source=str(path))


def parse_config(text: str, *, source: str = "config") -> Config:
    """Pure: parse and validate config TOML.

    Raises:
        ConfigError: invalid TOML, unknown keys, wrong types or out-of-range values. The
            message names ``source`` so the user knows which file to fix.
    """
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: invalid TOML ({exc}).") from exc

    _check_schema(document, source)
    location = document.get("location", {})
    display = document.get("display", {})

    latitude, longitude = location.get("latitude"), location.get("longitude")
    if (latitude is None) != (longitude is None):
        raise ConfigError(f"{source}: set both latitude and longitude, or neither.")
    if latitude is not None:
        try:
            coordinates = make_location(float(latitude), float(longitude))  # range check
        except ValueError as exc:
            raise ConfigError(f"{source}: {exc}.") from None
        latitude, longitude = coordinates.latitude, coordinates.longitude

    city = location.get("city")
    if city is not None and not city.strip():
        raise ConfigError(f"{source}: city must not be empty.")

    return Config(
        city=city.strip() if city else None,
        latitude=latitude,
        longitude=longitude,
        units=_parse_choice(display.get("units"), Units, "units", source),
        output_format=_parse_choice(display.get("format"), OutputFormat, "format", source),
        hourly=display.get("hourly"),
        daily=display.get("daily"),
    )


def write_config_template(path: Path, *, overwrite: bool = False) -> None:
    """Create a commented starter config.

    Raises:
        ConfigError: the file exists (and ``overwrite`` is false) or can't be written.
    """
    if path.exists() and not overwrite:
        raise ConfigError(f"{path} already exists. Use --force to overwrite it.")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CONFIG_TEMPLATE, encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Could not write config file {path}: {exc.strerror}.") from exc


def _check_schema(document: dict[str, Any], source: str) -> None:
    for table_name, table in document.items():
        if table_name not in _SCHEMA:
            raise ConfigError(f"{source}: unknown section [{table_name}].")
        if not isinstance(table, dict):
            raise ConfigError(f"{source}: [{table_name}] must be a table.")
        for key, value in table.items():
            expected = _SCHEMA[table_name].get(key)
            if expected is None:
                raise ConfigError(f"{source}: unknown setting {table_name}.{key}.")
            # bool is a subclass of int; don't let `latitude = true` pass as a number.
            if not isinstance(value, expected) or (
                bool not in expected and isinstance(value, bool)
            ):
                names = " or ".join(t.__name__ for t in expected)
                raise ConfigError(f"{source}: {table_name}.{key} must be a {names}.")


def _parse_choice[E: StrEnum](
    value: str | None, choices: type[E], name: str, source: str
) -> E | None:
    if value is None:
        return None
    try:
        return choices(value)
    except ValueError:
        allowed = ", ".join(f'"{choice}"' for choice in choices)
        raise ConfigError(f"{source}: {name} must be one of {allowed}.") from None
