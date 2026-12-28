"""End-to-end CLI tests: real argument parsing and wiring, mocked HTTP."""

import io
import json
import sys

import httpx
import pytest

from desk_rain import __version__
from desk_rain.cli.main import EXIT_FAILURE, EXIT_OK, _use_utf8_output, main
from desk_rain.core.geocoding import GEOCODING_URL
from desk_rain.core.location import IPINFO_URL
from desk_rain.core.weather_client import FORECAST_URL


@pytest.fixture
def mocked_services(mock_api, load_fixture):
    mock_api.get(IPINFO_URL, name="ipinfo").respond(json=load_fixture("ipinfo_denver.json"))
    mock_api.get(FORECAST_URL, name="forecast").respond(
        json=load_fixture("forecast_current_imperial.json")
    )
    return mock_api


def test_default_run_uses_ip_location_and_prints_report(mocked_services, capsys) -> None:
    assert main([]) == EXIT_OK

    assert capsys.readouterr().out.splitlines() == [
        "Denver, Colorado, US",
        "Partly cloudy · 41°F (feels like 36°F)",
        "Humidity 48% · Wind 9 mph NW · Precip 0.00 in",
        "Updated 2:15 PM MST",
    ]


def test_city_flag_uses_geocoding_and_skips_ip_lookup(mocked_services, load_fixture, capsys):
    mocked_services.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))

    assert main(["--city", "London"]) == EXIT_OK

    assert capsys.readouterr().out.startswith("London, England, GB\n")
    assert not mocked_services.routes["ipinfo"].called


def test_lat_lon_flags_skip_all_location_lookups(mocked_services, capsys) -> None:
    assert main(["--lat", "39.74", "--lon", "-104.99"]) == EXIT_OK

    assert capsys.readouterr().out.startswith("39.7400, -104.9900\n")
    forecast_params = mocked_services.routes["forecast"].calls.last.request.url.params
    assert (forecast_params["latitude"], forecast_params["longitude"]) == ("39.74", "-104.99")


def test_metric_units_change_symbols(mocked_services, capsys) -> None:
    assert main(["--units", "metric"]) == EXIT_OK

    output = capsys.readouterr().out
    assert "°C" in output
    assert "km/h" in output
    assert "mm" in output


def test_json_output_is_machine_readable(mocked_services, capsys) -> None:
    assert main(["--json"]) == EXIT_OK

    data = json.loads(capsys.readouterr().out)
    assert data["location"]["display_name"] == "Denver, Colorado, US"
    assert data["current"]["temperature"] == 41.3
    assert data["current"]["description"] == "Partly cloudy"
    assert data["current"]["units"] == "imperial"
    assert data["current"]["observed_at"] == "2026-12-28T14:15:00-07:00"


def test_calm_wind_omits_direction(mock_api, load_fixture, capsys) -> None:
    forecast = load_fixture("forecast_current_imperial.json")
    forecast["current"]["wind_speed_10m"] = 0.3
    mock_api.get(IPINFO_URL, name="ipinfo").respond(json=load_fixture("ipinfo_denver.json"))
    mock_api.get(FORECAST_URL).respond(json=forecast)

    assert main([]) == EXIT_OK

    assert "Wind calm" in capsys.readouterr().out


def test_unknown_city_fails_with_message(mock_api, load_fixture, capsys) -> None:
    mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_no_results.json"))

    assert main(["--city", "Atlantis"]) == EXIT_FAILURE

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "No place found matching 'Atlantis'" in captured.err


def test_offline_fails_with_message(mock_api, capsys) -> None:
    mock_api.get(IPINFO_URL).mock(side_effect=httpx.ConnectError("offline"))

    assert main([]) == EXIT_FAILURE

    assert "internet connection" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["--lat", "10"],
        ["--lon", "10"],
        ["--lat", "91", "--lon", "0"],
        ["--lat", "abc", "--lon", "0"],
        ["--city", "   "],
        ["--units", "kelvin"],
    ],
)
def test_invalid_arguments_are_usage_errors(argv: list[str], capsys) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)

    assert exit_info.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_version_flag_prints_package_version(capsys) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_output_is_utf8_even_when_stream_defaults_to_cp1252(monkeypatch) -> None:
    """Regression: piped output on Windows defaults to cp1252 and crashed on 'Łódź'."""
    buffer = io.BytesIO()
    cp1252_stream = io.TextIOWrapper(buffer, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", cp1252_stream)

    _use_utf8_output()
    print("Łódź")
    sys.stdout.flush()

    assert buffer.getvalue().decode("utf-8").strip() == "Łódź"
