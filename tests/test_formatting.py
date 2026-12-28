from datetime import timedelta

import pytest

from desk_rain.core.formatting import (
    describe_us_aqi,
    describe_uv_index,
    format_duration,
    format_pressure,
    format_snowfall,
    format_visibility,
)
from desk_rain.core.models import Units


@pytest.mark.parametrize(
    ("units", "expected"), [(Units.IMPERIAL, "30.09 inHg"), (Units.METRIC, "1019 hPa")]
)
def test_pressure_follows_the_unit_system(units, expected) -> None:
    assert format_pressure(1018.9, units) == expected


@pytest.mark.parametrize(
    ("value", "units", "expected"),
    [
        (79200.0, Units.IMPERIAL, "10+ mi"),  # 15 miles: beyond the cap
        (26400.0, Units.IMPERIAL, "5 mi"),
        (2640.0, Units.IMPERIAL, "0.5 mi"),
        (24140.0, Units.METRIC, "10+ km"),
        (3000.0, Units.METRIC, "3 km"),
        (400.0, Units.METRIC, "0.4 km"),
    ],
)
def test_visibility(value, units, expected) -> None:
    assert format_visibility(value, units) == expected


def test_snowfall_units() -> None:
    assert (format_snowfall(5.2, Units.IMPERIAL), format_snowfall(3, Units.METRIC)) == (
        "5.2 in",
        "3.0 cm",
    )


def test_duration() -> None:
    assert format_duration(timedelta(seconds=33784)) == "9h 23m"
    assert format_duration(timedelta(minutes=5)) == "0h 05m"


@pytest.mark.parametrize(
    ("uv", "category"),
    [(0, "Low"), (2.4, "Low"), (2.6, "Moderate"), (6, "High"), (8, "Very high"), (11, "Extreme")],
)
def test_uv_categories(uv, category) -> None:
    assert describe_uv_index(uv) == category


@pytest.mark.parametrize(
    ("aqi", "category"),
    [(12, "Good"), (51, "Moderate"), (150, "Unhealthy for sensitive groups"), (301, "Hazardous")],
)
def test_us_aqi_categories(aqi, category) -> None:
    assert describe_us_aqi(aqi) == category
