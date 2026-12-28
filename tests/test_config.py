import pytest

from desk_rain.core.config import (
    CONFIG_TEMPLATE,
    Config,
    OutputFormat,
    load_config,
    parse_config,
    save_config_updates,
    save_places,
    update_config_text,
    write_config_template,
)
from desk_rain.core.errors import ConfigError
from desk_rain.core.models import Units, make_location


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


# --- Updating (GUI settings) ----------------------------------------------------------------


def test_update_keeps_comments_and_untouched_settings() -> None:
    text = '# my notes\n[location]\ncity = "Paris"  # home\n\n[display]\nhourly = true\n'

    updated = update_config_text(text, {("display", "units"): "metric"})

    assert "# my notes" in updated
    assert 'city = "Paris"  # home' in updated
    assert parse_config(updated) == Config(city="Paris", units=Units.METRIC, hourly=True)


def test_update_removes_keys_and_creates_sections() -> None:
    updated = update_config_text(
        '[location]\ncity = "Paris"\n',
        {("location", "city"): None, ("location", "latitude"): None, ("display", "daily"): True},
    )
    assert parse_config(updated) == Config(daily=True)


def test_update_refuses_to_produce_an_invalid_config() -> None:
    with pytest.raises(ConfigError, match="units must be one of"):
        update_config_text("", {("display", "units"): "kelvin"})


def test_save_starts_from_the_template_and_round_trips(tmp_path) -> None:
    path = tmp_path / "new" / "config.toml"

    config = save_config_updates(path, {("location", "city"): "Oslo"})

    assert config == Config(city="Oslo")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# desk-rain configuration")  # template comments kept
    assert load_config(path) == config
    assert not list(path.parent.glob("*.tmp"))  # temp file renamed into place


def test_save_leaves_the_file_alone_when_the_result_is_invalid(tmp_path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[location]\ncity = "Paris"\n', encoding="utf-8")

    with pytest.raises(ConfigError):
        save_config_updates(path, {("location", "latitude"): 10.0})  # longitude missing

    assert path.read_text(encoding="utf-8") == '[location]\ncity = "Paris"\n'


# --- Desktop settings and saved places ------------------------------------------------------


def test_desktop_settings_and_places_are_parsed() -> None:
    config = parse_config(
        "[desktop]\nalways_on_top = true\nanimations = false\n\n"
        '[[places]]\ncity = "Paris"\ncountry = "FR"\nlatitude = 48.85\nlongitude = 2.35\n\n'
        "[[places]]\nlatitude = -33.87\nlongitude = 151.21\n"
    )

    assert (config.always_on_top, config.animations, config.notifications) == (True, False, None)
    assert [(p.city, p.latitude) for p in config.places] == [("Paris", 48.85), (None, -33.87)]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[[places]]\ncity = 'Paris'\n", "place 1 needs a latitude and a longitude"),
        ("[[places]]\nlatitude = 91\nlongitude = 0\n", "place 1: latitude must be between"),
        ("[[places]]\nlatitude = 1\nlongitude = 2\nnickname = 'x'\n", "unknown setting places.nickname"),
        ("places = 3\n", "places must be written as"),
    ],
)  # fmt: skip
def test_invalid_places_are_rejected(text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_config(text)


def test_save_places_replaces_the_list_and_keeps_the_rest(tmp_path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('# mine\n[display]\nunits = "metric"\n', encoding="utf-8")
    paris = make_location(48.85, 2.35, city="Paris", country="FR")
    oslo = make_location(59.91, 10.75, city="Oslo", region="Oslo", country="NO")

    assert save_places(path, (paris, oslo)).places == (paris, oslo)
    config = save_places(path, (oslo,))

    assert config.places == (oslo,)
    assert config.units is Units.METRIC
    assert path.read_text(encoding="utf-8").startswith("# mine")
    assert save_places(path, ()).places == ()
    assert "[[places]]" not in path.read_text(encoding="utf-8")
