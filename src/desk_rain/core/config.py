"""User configuration: a TOML file, hand-edited or updated by the GUI's settings screen.

Every field is optional; ``None`` means "not set", so callers can layer
command-line flags > config file > built-in defaults. Updates go through tomlkit so the
user's comments and layout survive.
"""

import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError

from desk_rain.core.errors import ConfigError
from desk_rain.core.models import Location, Units, make_location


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
    # Desktop app only.
    always_on_top: bool | None = None
    animations: bool | None = None
    notifications: bool | None = None
    places: tuple[Location, ...] = ()  # saved places, in the user's order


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

[desktop]
# Desktop app only.
# always_on_top = false  # keep the weather window above other windows
# animations = true      # animate the sky; turn off to save battery
# notifications = true   # rain soon, severe weather

# Saved places, added from the desktop app's menu. Each looks like:
# [[places]]
# city = "Paris"
# country = "FR"
# latitude = 48.8534
# longitude = 2.3488
"""

# (section, key) -> new value, or None to remove the key. Values are plain str/float/bool.
type ConfigUpdates = Mapping[tuple[str, str], str | float | bool | None]

# (table, key) -> expected Python type(s); used both to reject typos and to type-check values.
_SCHEMA: dict[str, dict[str, tuple[type, ...]]] = {
    "location": {"city": (str,), "latitude": (int, float), "longitude": (int, float)},
    "display": {"units": (str,), "format": (str,), "hourly": (bool,), "daily": (bool,)},
    "desktop": {"always_on_top": (bool,), "animations": (bool,), "notifications": (bool,)},
}
_PLACE_SCHEMA: dict[str, tuple[type, ...]] = {
    "city": (str,),
    "region": (str,),
    "country": (str,),
    "latitude": (int, float),
    "longitude": (int, float),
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
    desktop = document.get("desktop", {})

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
        always_on_top=desktop.get("always_on_top"),
        animations=desktop.get("animations"),
        notifications=desktop.get("notifications"),
        places=_parse_places(document.get("places", []), source),
    )


def update_config_text(text: str, updates: ConfigUpdates, *, source: str = "config") -> str:
    """Pure: apply ``updates`` to config TOML, keeping comments and layout.

    The result is validated with ``parse_config``, so an update can never produce a file the
    app would then refuse to load.

    Raises:
        ConfigError: ``text`` isn't valid TOML, or the updated config is invalid.
    """
    try:
        document = tomlkit.parse(text)
    except TOMLKitError as exc:
        raise ConfigError(f"{source}: invalid TOML ({exc}).") from exc

    for (section, key), value in updates.items():
        table = document.get(section)
        if value is None:
            if table is not None and key in table:
                del table[key]
            continue
        if table is None:
            table = tomlkit.table()
            document.add(section, table)
        table[key] = value

    updated = tomlkit.dumps(document)
    parse_config(updated, source=source)
    return updated


def replace_places_text(text: str, places: tuple[Location, ...], *, source: str = "config") -> str:
    """Pure: set the saved places (``[[places]]``), keeping everything else as written.

    Raises:
        ConfigError: ``text`` isn't valid TOML, or the result is invalid.
    """
    try:
        document = tomlkit.parse(text)
    except TOMLKitError as exc:
        raise ConfigError(f"{source}: invalid TOML ({exc}).") from exc

    if "places" in document:
        del document["places"]
    if places:
        tables = tomlkit.aot()
        for place in places:
            table = tomlkit.table()
            for key in ("city", "region", "country"):
                if value := getattr(place, key):
                    table[key] = value
            table["latitude"], table["longitude"] = place.latitude, place.longitude
            tables.append(table)
        document["places"] = tables

    updated = tomlkit.dumps(document)
    parse_config(updated, source=source)
    return updated


def save_config_updates(path: Path, updates: ConfigUpdates) -> Config:
    """Apply ``updates`` to the config file (starting from the template if it doesn't exist)
    and return the resulting config.

    Raises:
        ConfigError: the file can't be read or written, or the result would be invalid.
    """
    return _rewrite_config(path, lambda text: update_config_text(text, updates, source=str(path)))


def save_places(path: Path, places: tuple[Location, ...]) -> Config:
    """Replace the saved places in the config file and return the resulting config.

    Raises:
        ConfigError: the file can't be read or written.
    """
    return _rewrite_config(path, lambda text: replace_places_text(text, places, source=str(path)))


def _rewrite_config(path: Path, transform: Callable[[str], str]) -> Config:
    """Read the config (or the template), apply a validated text ``transform``, write it back."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = CONFIG_TEMPLATE
    except OSError as exc:
        raise ConfigError(f"Could not read config file {path}: {exc.strerror}.") from exc

    updated = transform(text)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write then rename, so a crash can't leave a half-written config behind.
        temp_path = path.with_suffix(".toml.tmp")
        temp_path.write_text(updated, encoding="utf-8")
        temp_path.replace(path)
    except OSError as exc:
        raise ConfigError(f"Could not write config file {path}: {exc.strerror}.") from exc
    return parse_config(updated, source=str(path))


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
        if table_name == "places":
            if not isinstance(table, list) or not all(isinstance(t, dict) for t in table):
                raise ConfigError(f"{source}: places must be written as [[places]] tables.")
            for place in table:
                _check_table(place, _PLACE_SCHEMA, "places", source)
            continue
        if table_name not in _SCHEMA:
            raise ConfigError(f"{source}: unknown section [{table_name}].")
        if not isinstance(table, dict):
            raise ConfigError(f"{source}: [{table_name}] must be a table.")
        _check_table(table, _SCHEMA[table_name], table_name, source)


def _check_table(
    table: dict[str, Any], schema: dict[str, tuple[type, ...]], table_name: str, source: str
) -> None:
    for key, value in table.items():
        expected = schema.get(key)
        if expected is None:
            raise ConfigError(f"{source}: unknown setting {table_name}.{key}.")
        # bool is a subclass of int; don't let `latitude = true` pass as a number.
        if not isinstance(value, expected) or (bool not in expected and isinstance(value, bool)):
            names = " or ".join(t.__name__ for t in expected)
            raise ConfigError(f"{source}: {table_name}.{key} must be a {names}.")


def _parse_places(tables: list[dict[str, Any]], source: str) -> tuple[Location, ...]:
    places = []
    for number, table in enumerate(tables, start=1):
        if "latitude" not in table or "longitude" not in table:
            raise ConfigError(f"{source}: place {number} needs a latitude and a longitude.")
        try:
            places.append(
                make_location(
                    float(table["latitude"]),
                    float(table["longitude"]),
                    city=table.get("city"),
                    region=table.get("region"),
                    country=table.get("country"),
                )
            )
        except ValueError as exc:
            raise ConfigError(f"{source}: place {number}: {exc}.") from None
    return tuple(places)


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
