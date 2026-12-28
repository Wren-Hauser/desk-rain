"""End-to-end CLI tests: real argument parsing and wiring, mocked HTTP.

Behaviour already covered by unit tests (parsing, retry policy, cache rules, precedence) is
only checked here where the CLI wires it together.
"""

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
    """IP lookup plus a forecast response that includes hourly and daily data."""
    mock_api.get(IPINFO_URL, name="ipinfo").respond(json=load_fixture("ipinfo_denver.json"))
    mock_api.get(FORECAST_URL, name="forecast").respond(
        json=load_fixture("forecast_full_imperial.json")
    )
    return mock_api


def test_default_run_prints_current_weather_for_ip_location(mocked_services, capsys) -> None:
    assert main([]) == EXIT_OK

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "Denver, Colorado, US",
        "Partly cloudy · 41°F (feels like 36°F)",
        "Humidity 48% · Wind 9 mph NW · Precip 0.00 in",
        "Updated 2:15 PM MST",
    ]
    assert captured.err == ""


def test_city_flag_uses_geocoding_instead_of_ip(mocked_services, load_fixture, capsys) -> None:
    mocked_services.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))

    assert main(["--city", "London"]) == EXIT_OK

    assert capsys.readouterr().out.startswith("London, England, GB\n")
    assert not mocked_services.routes["ipinfo"].called


def test_hourly_and_daily_flags_request_and_print_forecasts(mocked_services, capsys) -> None:
    assert main(["--hourly", "--daily"]) == EXIT_OK

    output = capsys.readouterr().out
    assert "Next 3 hours" in output
    assert "Next 2 days" in output
    sent = mocked_services.routes["forecast"].calls.last.request.url.params
    assert (sent["forecast_hours"], sent["forecast_days"]) == ("12", "7")


def test_json_output(mocked_services, capsys) -> None:
    assert main(["--json", "--hourly", "--daily"]) == EXIT_OK

    data = json.loads(capsys.readouterr().out)
    assert data["location"]["display_name"] == "Denver, Colorado, US"
    assert data["current"]["observed_at"] == "2026-12-28T14:15:00-07:00"
    assert data["current"]["description"] == "Partly cloudy"
    assert data["current"]["units"] == "imperial"
    assert data["hourly"][2]["precipitation_probability"] is None
    assert data["daily"][1]["day"] == "2026-12-29"


@pytest.mark.parametrize(
    ("argv", "rich_expected"), [(["--hourly"], True), (["--plain"], False)], ids=["auto", "plain"]
)
def test_output_format_on_an_interactive_terminal(
    mocked_services, monkeypatch, capsys, argv, rich_expected
) -> None:
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    assert main(argv) == EXIT_OK

    plain_layout = "Partly cloudy · 41°F" in capsys.readouterr().out
    assert plain_layout is not rich_expected


def test_repeat_runs_use_the_cache_until_refresh(mocked_services) -> None:
    routes = mocked_services.routes
    main([])
    main([])
    assert (routes["ipinfo"].call_count, routes["forecast"].call_count) == (1, 1)

    main(["--refresh"])
    assert (routes["ipinfo"].call_count, routes["forecast"].call_count) == (2, 2)


def test_config_file_supplies_defaults(mock_api, load_fixture, isolated_user_dirs, capsys):
    config_path = isolated_user_dirs / "config" / "config.toml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text(
        '[location]\ncity = "London"\n\n[display]\nunits = "metric"\n', encoding="utf-8"
    )
    mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))
    mock_api.get(FORECAST_URL).respond(json=load_fixture("forecast_current_imperial.json"))

    assert main([]) == EXIT_OK

    output = capsys.readouterr().out
    assert output.startswith("London, England, GB\n")
    assert "°C" in output


def test_config_option_and_invalid_config(tmp_path, capsys) -> None:
    other = tmp_path / "other.toml"
    other.write_text("[display]\ncolour = 'blue'\n", encoding="utf-8")

    assert main(["--config", str(other)]) == EXIT_FAILURE

    assert f"{other}: unknown setting display.colour" in capsys.readouterr().err


def test_config_commands(isolated_user_dirs, capsys) -> None:
    config_path = isolated_user_dirs / "config" / "config.toml"

    assert main(["config", "path"]) == EXIT_OK
    assert capsys.readouterr().out.strip() == str(config_path)

    assert main(["config", "init"]) == EXIT_OK
    assert config_path.exists()
    assert main(["config", "init"]) == EXIT_FAILURE
    assert "already exists" in capsys.readouterr().err
    assert main(["config", "init", "--force"]) == EXIT_OK


def test_unknown_city_fails_with_message(mock_api, load_fixture, capsys) -> None:
    mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_no_results.json"))

    assert main(["--city", "Atlantis"]) == EXIT_FAILURE

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "No place found matching 'Atlantis'" in captured.err


def test_offline_retries_then_fails_with_message(mock_api, capsys) -> None:
    ipinfo = mock_api.get(IPINFO_URL).mock(side_effect=httpx.ConnectError("offline"))

    assert main([]) == EXIT_FAILURE

    assert ipinfo.call_count == 3
    assert "internet connection" in capsys.readouterr().err


def test_verbose_logs_requests_and_cache_to_stderr(mocked_services, capsys) -> None:
    main(["--verbose"])
    main(["--verbose"])

    err = capsys.readouterr().err
    assert "GET https://ipinfo.io/json" in err
    assert "cache miss" in err
    assert "cache hit" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["--lat", "10"],
        ["--lon", "10"],
        ["--lat", "91", "--lon", "0"],
        ["--lat", "abc", "--lon", "0"],
        ["--city", "   "],
        ["--units", "kelvin"],
        ["--json", "--plain"],
        ["config"],
    ],
)
def test_invalid_arguments_are_usage_errors(argv: list[str], capsys) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)

    assert exit_info.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_version_flag(capsys) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_output_is_utf8_even_when_stream_defaults_to_cp1252(monkeypatch) -> None:
    """Regression: piped output on Windows defaults to cp1252 and crashed on 'Łódź'."""
    buffer = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(buffer, encoding="cp1252"))

    _use_utf8_output()
    print("Łódź")
    sys.stdout.flush()

    assert buffer.getvalue().decode("utf-8").strip() == "Łódź"
