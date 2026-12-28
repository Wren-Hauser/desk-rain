import pytest

from desk_rain.core.compass import degrees_to_compass
from desk_rain.core.wmo_codes import describe_weather_code


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (0, "Clear sky"),
        (2, "Partly cloudy"),
        (63, "Moderate rain"),
        (99, "Thunderstorm with heavy hail"),
    ],
)
def test_known_weather_codes(code: int, expected: str) -> None:
    assert describe_weather_code(code) == expected


def test_unknown_weather_code_is_reported_not_hidden() -> None:
    assert describe_weather_code(42) == "Unknown conditions (code 42)"


@pytest.mark.parametrize(
    ("degrees", "expected"),
    [
        (0, "N"),
        (11.24, "N"),
        (11.25, "NNE"),
        (45, "NE"),
        (90, "E"),
        (180, "S"),
        (269, "W"),
        (315, "NW"),
        (348.75, "N"),
        (359.9, "N"),
        (360, "N"),
        (-90, "W"),
    ],
)
def test_degrees_to_compass(degrees: float, expected: str) -> None:
    assert degrees_to_compass(degrees) == expected
