"""Controller tests: real widgets and background thread, fake services (no network, no files)."""

import threading
from dataclasses import replace

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QDialog, QMenu

from desk_rain.core.config import Config
from desk_rain.core.errors import ConfigError, LocationNotFoundError, ServiceUnavailableError
from desk_rain.core.location import IPINFO_URL
from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import FORECAST_URL, parse_forecast
from desk_rain.gui.app import Services, create_controller, production_services
from desk_rain.gui.main_window import build_main_window

DENVER = make_location(39.74, -104.99, city="Denver", country="US")
PARIS_FR = make_location(48.85, 2.35, city="Paris", country="FR")
PARIS_TX = make_location(33.66, -95.56, city="Paris", region="Texas", country="US")


@pytest.fixture
def forecast(load_fixture):
    return parse_forecast(
        load_fixture("forecast_current_imperial.json"), ForecastQuery(Units.IMPERIAL)
    )


@pytest.fixture
def calls():
    return []


@pytest.fixture
def fetch_failures() -> list[Exception]:
    """Put an exception here to make the fake fetch_report raise it."""
    return []


@pytest.fixture
def services(forecast, calls, fetch_failures) -> Services:
    """Fakes that record calls and run on the worker thread like the real ones."""

    def fetch_report(config, searched, bypass_cache):
        calls.append(("fetch", config, searched, bypass_cache, threading.current_thread().name))
        if fetch_failures:
            raise fetch_failures[0]
        return WeatherReport(searched or DENVER, forecast)

    def search_places(name):
        calls.append(("search", name))
        if name == "Atlantis":
            raise LocationNotFoundError("No place found matching 'Atlantis'.")
        return {"Paris": (PARIS_FR, PARIS_TX), "Denver": (DENVER,)}[name]

    def save_config(updates):
        calls.append(("save", dict(updates)))
        return Config(city="Oslo", units=Units.METRIC)

    return Services(lambda: Config(), save_config, fetch_report, search_places)


@pytest.fixture
def app(qtbot, services):
    widgets = build_main_window()
    qtbot.addWidget(widgets.window)
    pool = QThreadPool()
    pool.setMaxThreadCount(1)
    controller = create_controller(widgets, services, pool)
    yield widgets, controller
    pool.waitForDone(2000)


def _wait_idle(qtbot, controller) -> None:
    qtbot.waitUntil(lambda: not controller.state().view.busy, timeout=2000)


def test_loads_off_the_ui_thread_and_shows_the_report(qtbot, app, calls) -> None:
    widgets, controller = app

    controller.load_weather(False)
    assert widgets.status.text() == "Updating…"
    assert not widgets.refresh_button.isEnabled()
    _wait_idle(qtbot, controller)

    assert calls[0][4] != threading.current_thread().name  # ran on the worker
    assert widgets.temperature.text() == "41°F"
    assert widgets.location.text() == "Denver, US"
    assert widgets.icon.property("icon_name") == "partly-cloudy-day"
    assert widgets.refresh_button.isEnabled()


def test_refresh_button_bypasses_the_cache(qtbot, app, calls) -> None:
    widgets, controller = app

    widgets.refresh_button.click()
    _wait_idle(qtbot, controller)

    assert calls[-1][3] is True


def test_failure_keeps_the_last_report(qtbot, app, fetch_failures) -> None:
    widgets, controller = app
    controller.load_weather(False)
    _wait_idle(qtbot, controller)

    fetch_failures.append(ServiceUnavailableError("Could not reach api.open-meteo.com."))
    controller.load_weather(True)
    _wait_idle(qtbot, controller)

    assert widgets.temperature.text() == "41°F"
    assert widgets.status.text() == "Could not reach api.open-meteo.com. Showing the last update."


def test_unexpected_exceptions_are_shown_not_raised(qtbot, app, fetch_failures) -> None:
    widgets, controller = app
    fetch_failures.append(ZeroDivisionError("division by zero"))

    controller.load_weather(False)
    _wait_idle(qtbot, controller)

    assert widgets.status.text().startswith("Something went wrong: division by zero")


def test_single_search_match_is_shown_directly(qtbot, app, calls) -> None:
    widgets, controller = app

    widgets.search_field.setText("  Denver ")
    widgets.search_field.returnPressed.emit()
    qtbot.waitUntil(lambda: any(call[0] == "fetch" for call in calls), timeout=2000)
    _wait_idle(qtbot, controller)

    assert ("search", "Denver") in calls
    assert controller.state().view.searched_location == DENVER
    assert widgets.my_location_button.isEnabled()


def test_ambiguous_search_offers_a_choice(qtbot, app, calls) -> None:
    widgets, controller = app

    controller.search("Paris")
    qtbot.waitUntil(lambda: widgets.window.findChild(QMenu) is not None, timeout=2000)
    menu = widgets.window.findChild(QMenu)

    assert [action.text() for action in menu.actions()] == ["Paris, FR", "Paris, Texas, US"]
    menu.actions()[1].trigger()
    _wait_idle(qtbot, controller)

    assert widgets.location.text() == "Paris, Texas, US"


def test_search_errors_are_shown(qtbot, app) -> None:
    widgets, controller = app

    controller.search("Atlantis")
    _wait_idle(qtbot, controller)

    assert widgets.status.text() == "No place found matching 'Atlantis'."


def test_my_location_returns_to_the_default(qtbot, app, calls) -> None:
    widgets, controller = app
    controller.search("Denver")
    qtbot.waitUntil(lambda: widgets.my_location_button.isEnabled(), timeout=2000)

    widgets.my_location_button.click()
    _wait_idle(qtbot, controller)

    assert calls[-1][2] is None  # fetched for the default location
    assert widgets.search_field.text() == ""
    assert not widgets.my_location_button.isEnabled()


def test_outdated_responses_are_ignored(qtbot, app) -> None:
    widgets, controller = app
    controller.load_weather(False)
    controller.search("Atlantis")  # supersedes the load before it finishes
    _wait_idle(qtbot, controller)
    qtbot.wait(50)  # let any stale callback arrive

    assert controller.state().view.report is None
    assert widgets.status.text() == "No place found matching 'Atlantis'."


def test_settings_are_saved_then_weather_reloads(qtbot, app, calls) -> None:
    widgets, controller = app
    controller.search("Denver")
    _wait_idle(qtbot, controller)

    controller.open_settings()
    widgets.window.findChild(QDialog).accept()  # defaults: automatic location, imperial
    _wait_idle(qtbot, controller)

    assert ("save", {("display", "units"): "imperial",
                     ("location", "city"): None, ("location", "latitude"): None,
                     ("location", "longitude"): None}) in calls  # fmt: skip
    assert controller.state().config == Config(city="Oslo", units=Units.METRIC)
    assert controller.state().view.searched_location is None  # back to the (new) default


def test_unreadable_config_is_reported_at_startup(qtbot, services) -> None:
    def broken():
        raise ConfigError("config.toml: unknown setting display.colour.")

    widgets = build_main_window()
    qtbot.addWidget(widgets.window)
    controller = create_controller(widgets, replace(services, load_config=broken), QThreadPool())

    assert controller.state().config == Config()
    assert widgets.status.text() == "config.toml: unknown setting display.colour."


def test_production_services_fetch_through_the_cache(mock_api, load_fixture, http_client, tmp_path):
    ipinfo = mock_api.get(IPINFO_URL).respond(json=load_fixture("ipinfo_denver.json"))
    forecast = mock_api.get(FORECAST_URL).respond(
        json=load_fixture("forecast_current_imperial.json")
    )
    services = production_services(http_client, tmp_path / "config.toml", tmp_path / "cache")

    first = services.fetch_report(Config(units=Units.METRIC), None, False)
    services.fetch_report(Config(units=Units.METRIC), None, False)
    services.fetch_report(Config(units=Units.METRIC), None, True)

    assert first.location.city == "Denver"
    assert "temperature_unit" not in forecast.calls.last.request.url.params  # metric
    assert (ipinfo.call_count, forecast.call_count) == (2, 2)  # one cache hit, one bypass
