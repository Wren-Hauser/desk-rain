import pytest

from desk_rain.cli.main import parse_args
from desk_rain.cli.settings import DAILY_FORECAST_DAYS, HOURLY_FORECAST_HOURS, resolve_settings
from desk_rain.core.config import Config, OutputFormat
from desk_rain.core.models import ForecastQuery, Units


def _settings(argv: list[str], config: Config | None = None):
    return resolve_settings(parse_args(argv), config or Config())


def test_built_in_defaults() -> None:
    settings = _settings([])

    assert (settings.city, settings.latitude, settings.longitude) == (None, None, None)
    assert settings.query == ForecastQuery(Units.IMPERIAL)
    assert settings.output_format is OutputFormat.AUTO
    assert settings.refresh is False


def test_config_fills_in_unset_flags() -> None:
    config = Config(
        city="Denver", units=Units.METRIC, output_format=OutputFormat.PLAIN, hourly=True
    )
    settings = _settings([], config)

    assert settings.city == "Denver"
    assert settings.query == ForecastQuery(Units.METRIC, hourly_hours=HOURLY_FORECAST_HOURS)
    assert settings.output_format is OutputFormat.PLAIN


def test_flags_override_config() -> None:
    config = Config(units=Units.METRIC, output_format=OutputFormat.PLAIN, hourly=True)
    settings = _settings(["--units", "imperial", "--json", "--no-hourly", "--daily"], config)

    assert settings.query == ForecastQuery(Units.IMPERIAL, daily_days=DAILY_FORECAST_DAYS)
    assert settings.output_format is OutputFormat.JSON


@pytest.mark.parametrize(
    ("argv", "config", "expected"),
    [
        # Configured coordinates would otherwise win over the city by precedence.
        (["--city", "London"], Config(latitude=1.0, longitude=2.0), ("London", None, None)),
        (["--lat", "1", "--lon", "2"], Config(city="Denver"), (None, 1.0, 2.0)),
    ],
)
def test_any_location_flag_replaces_config_location_entirely(argv, config, expected) -> None:
    settings = _settings(argv, config)
    assert (settings.city, settings.latitude, settings.longitude) == expected
