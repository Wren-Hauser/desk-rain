import pytest

from desk_rain.core.config import (
    CONFIG_TEMPLATE,
    Config,
    OutputFormat,
    load_config,
    parse_config,
    write_config_template,
)
from desk_rain.core.errors import ConfigError
from desk_rain.core.models import Units


def test_empty_config_sets_nothing() -> None:
    assert parse_config("") == Config()


def test_template_is_valid_and_sets_nothing() -> None:
    """Every line of the template is commented out, so it must parse to defaults."""
    assert parse_config(CONFIG_TEMPLATE) == Config()


def test_full_config() -> None:
    text = """
        [location]
        city = " Denver "
        latitude = 39.7
        longitude = -105

        [display]
        units = "metric"
        format = "plain"
        hourly = true
        daily = false
    """
    assert parse_config(text) == Config(
        city="Denver",
        latitude=39.7,
        longitude=-105.0,
        units=Units.METRIC,
        output_format=OutputFormat.PLAIN,
        hourly=True,
        daily=False,
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[location\n", "invalid TOML"),
        ("[weather]\n", r"unknown section \[weather\]"),
        ("[display]\nunit = 'metric'\n", "unknown setting display.unit"),
        ("display = 1\n", r"\[display\] must be a table"),
        ("[display]\nhourly = 'yes'\n", "display.hourly must be a bool"),
        (
            "[location]\nlatitude = true\nlongitude = 1\n",
            "location.latitude must be a int or float",
        ),
        ("[location]\nlatitude = 10\n", "both latitude and longitude"),
        ("[location]\nlatitude = 91\nlongitude = 0\n", "latitude must be between"),
        ("[location]\nlatitude = 0\nlongitude = 181\n", "longitude must be between"),
        ("[location]\ncity = '  '\n", "city must not be empty"),
        ("[display]\nunits = 'kelvin'\n", 'units must be one of "imperial", "metric"'),
        ("[display]\nformat = 'xml'\n", "format must be one of"),
    ],
)
def test_invalid_config_is_rejected(text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_config(text, source="my.toml")


def test_error_messages_name_the_file() -> None:
    with pytest.raises(ConfigError, match=r"^my\.toml: "):
        parse_config("[nope]", source="my.toml")


def test_missing_file_means_no_settings(tmp_path) -> None:
    assert load_config(tmp_path / "absent.toml") == Config()


def test_load_reads_file(tmp_path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[display]\nunits = "metric"\n', encoding="utf-8")
    assert load_config(path).units is Units.METRIC


def test_write_template_creates_dirs_and_refuses_to_overwrite(tmp_path) -> None:
    path = tmp_path / "nested" / "config.toml"
    write_config_template(path)
    assert path.read_text(encoding="utf-8") == CONFIG_TEMPLATE

    path.write_text("# mine", encoding="utf-8")
    with pytest.raises(ConfigError, match="already exists"):
        write_config_template(path)
    assert path.read_text(encoding="utf-8") == "# mine"

    write_config_template(path, overwrite=True)
    assert path.read_text(encoding="utf-8") == CONFIG_TEMPLATE
