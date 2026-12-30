"""Controller tests: real widgets, timers and background thread; fake services (no network,
no files)."""

import threading
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt, QThreadPool
from PySide6.QtWidgets import QDialog, QMenu

from desk_rain.core.air_quality import AIR_QUALITY_URL
from desk_rain.core.config import Config
from desk_rain.core.errors import ConfigError, LocationNotFoundError, ServiceUnavailableError
from desk_rain.core.location import IPINFO_URL
from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import FORECAST_URL, parse_forecast
from desk_rain.gui import main_window as card
from desk_rain.gui.app import Services, create_controller, production_services
from desk_rain.gui.detail_layout import detail_layout
from desk_rain.gui.detail_view_model import DAYS_FETCHED, to_detail_view_model
from desk_rain.gui.detail_window import build_detail_window
from desk_rain.gui.placement import MARGIN
from desk_rain.gui.places import same_place

DENVER = make_location(39.74, -104.99, city="Denver", country="US")
PARIS_FR = make_location(48.85, 2.35, city="Paris", country="FR")
PARIS_TX = make_location(33.66, -95.56, city="Paris", region="Texas", country="US")

_CONFIG_FIELDS = {("display", "units"): "units", ("desktop", "always_on_top"): "always_on_top",
                  ("desktop", "animations"): "animations", ("desktop", "notifications"): "notifications",
                  ("location", "city"): "city", ("location", "latitude"): "latitude",
                  ("location", "longitude"): "longitude"}  # fmt: skip


@pytest.fixture
def forecast(load_fixture):
    return parse_forecast(
        load_fixture("forecast_full_imperial.json"), ForecastQuery(Units.IMPERIAL, 3, 2)
    )


@pytest.fixture
def world(forecast):
    """What the fakes see and record: calls made, the config "file", what fetches return."""
    return {
        "calls": [],
        "config": Config(),
        "fail_with": None,
        "forecast": forecast,
        "position": None,
        "detail_geometry": None,
    }


@pytest.fixture
def services(world) -> Services:
    """Fakes that record calls and run on the worker thread like the real ones."""
    calls = world["calls"]

    def fetch_report(config, place, bypass_cache):
        calls.append(("fetch", place, bypass_cache, threading.current_thread().name))
        if world["fail_with"]:
            raise world["fail_with"]
        return WeatherReport(place or DENVER, world["forecast"])

    def search_places(name):
        calls.append(("search", name))
        if name == "Atlantis":
            raise LocationNotFoundError("No place found matching 'Atlantis'.")
        return {"Paris": (PARIS_FR, PARIS_TX), "Denver": (DENVER,)}[name]

    def save_config(updates):
        calls.append(("save", dict(updates)))
        changes = {_CONFIG_FIELDS[key]: value for key, value in updates.items()}
        if "units" in changes:
            changes["units"] = Units(changes["units"])
        world["config"] = replace(world["config"], **changes)
        return world["config"]

    def save_places(places):
        calls.append(("places", places))
        world["config"] = replace(world["config"], places=places)
        return world["config"]

    def save_position(position):
        world["position"] = position

    def save_detail_geometry(geometry):
        world["detail_geometry"] = geometry

    return Services(
        lambda: world["config"],
        save_config,
        save_places,
        fetch_report,
        search_places,
        lambda: world["position"],
        save_position,
        lambda: world["detail_geometry"],
        save_detail_geometry,
    )


@pytest.fixture
def alerts():
    return []


@pytest.fixture
def make_app(qtbot, services, alerts):
    pools = []

    def make(**options):
        widgets = card.build_main_window()
        qtbot.addWidget(widgets.window)
        pool = QThreadPool()
        pool.setMaxThreadCount(1)
        pools.append(pool)
        controller = create_controller(widgets, services, pool, send_alert=alerts.append, **options)
        widgets.window.show()
        return widgets, controller

    yield make
    for pool in pools:
        pool.waitForDone(2000)


@pytest.fixture
def app(make_app):
    return make_app()


def _wait_idle(qtbot, controller) -> None:
    qtbot.waitUntil(lambda: not controller.state().view.busy, timeout=2000)


def _menu(controller) -> dict:
    """Top-level menu items by text (separators skipped)."""
    return {item.text: item for item in controller.menu_items() if item.text}


def _open_menu(widgets) -> QMenu | None:
    return next((menu for menu in widgets.window.findChildren(QMenu) if menu.isVisible()), None)


def _places_menu(controller) -> dict:
    return {item.text: item for item in _menu(controller)["Places"].children if item.text}


# --- Weather ---------------------------------------------------------------------------------


def test_loads_off_the_ui_thread_and_shows_the_report(qtbot, app, world) -> None:
    widgets, controller = app

    controller.load_weather(False)
    assert controller.state().view.busy
    _wait_idle(qtbot, controller)

    assert world["calls"][0][3] != threading.current_thread().name  # ran on the worker
    assert controller.state().view.report.location == DENVER
    assert widgets.handle.accessibleName() == "41°F Partly cloudy, Denver, US"
    assert not widgets.canvas.pixmap().isNull()  # the animation drew a frame


def test_refresh_bypasses_the_cache(qtbot, app, world) -> None:
    _, controller = app

    _menu(controller)["Refresh"].on_trigger()
    _wait_idle(qtbot, controller)

    assert world["calls"][-1][2] is True


def test_auto_refresh_uses_the_cache(qtbot, make_app, world) -> None:
    make_app(auto_refresh_ms=30)
    qtbot.waitUntil(lambda: len(world["calls"]) >= 2, timeout=2000)
    assert all(call[2] is False for call in world["calls"])


def test_failure_keeps_the_last_report(qtbot, app, world) -> None:
    _, controller = app
    controller.load_weather(False)
    _wait_idle(qtbot, controller)

    world["fail_with"] = ServiceUnavailableError("Could not reach api.open-meteo.com.")
    controller.load_weather(True)
    _wait_idle(qtbot, controller)

    view = controller.state().view
    assert view.report.location == DENVER
    assert view.error == "Could not reach api.open-meteo.com."


def test_unexpected_exceptions_are_shown_not_raised(qtbot, app, world) -> None:
    _, controller = app
    world["fail_with"] = ZeroDivisionError("division by zero")

    controller.load_weather(False)
    _wait_idle(qtbot, controller)

    assert controller.state().view.error == "Something went wrong: division by zero"


def test_outdated_responses_are_ignored(qtbot, app) -> None:
    _, controller = app
    controller.load_weather(False)
    controller.search("Atlantis")  # supersedes the load before it finishes
    _wait_idle(qtbot, controller)
    qtbot.wait(50)  # let any stale callback arrive

    assert controller.state().view.report is None
    assert controller.state().view.error == "No place found matching 'Atlantis'."


# --- Search and places -----------------------------------------------------------------------


def test_search_field_opens_and_a_single_match_is_shown(qtbot, app, world) -> None:
    widgets, controller = app

    _menu(controller)["Search for a place…"].on_trigger()
    assert widgets.search_field.isVisible()
    widgets.search_field.setText("  Denver ")
    widgets.search_field.returnPressed.emit()
    qtbot.waitUntil(lambda: any(call[0] == "fetch" for call in world["calls"]), timeout=2000)
    _wait_idle(qtbot, controller)

    assert ("search", "Denver") in world["calls"]
    assert controller.state().view.searched_location == DENVER
    assert not widgets.search_field.isVisible()


def test_escape_closes_the_search_field(qtbot, app) -> None:
    widgets, controller = app
    controller.open_search()
    qtbot.keyClick(widgets.search_field, Qt.Key.Key_Escape)
    assert not widgets.search_field.isVisible()


def test_ambiguous_search_offers_a_choice(qtbot, app) -> None:
    widgets, controller = app

    controller.search("Paris")
    qtbot.waitUntil(lambda: _open_menu(widgets) is not None, timeout=2000)
    chooser = _open_menu(widgets)

    assert [action.text() for action in chooser.actions()] == ["Paris, FR", "Paris, Texas, US"]
    chooser.actions()[1].trigger()
    _wait_idle(qtbot, controller)

    assert controller.state().view.report.location == PARIS_TX


def test_save_switch_and_remove_places(qtbot, app, world) -> None:
    _, controller = app
    controller.show_place(PARIS_FR)
    _wait_idle(qtbot, controller)

    _places_menu(controller)["Save Paris, FR"].on_trigger()
    assert world["config"].places == (PARIS_FR,)
    places = _places_menu(controller)
    assert places["Paris, FR"].checked and not places["My location"].checked

    places["My location"].on_trigger()
    _wait_idle(qtbot, controller)
    assert world["calls"][-1][1] is None  # fetched for the default location
    assert "Save Paris, FR" not in _places_menu(controller)  # nothing to save at home

    _places_menu(controller)["Paris, FR"].on_trigger()
    _wait_idle(qtbot, controller)
    _places_menu(controller)["Remove Paris, FR"].on_trigger()
    assert world["config"].places == ()


def test_same_place_compares_coordinates() -> None:
    assert same_place(PARIS_FR, make_location(48.850001, 2.35, city="Paris (renamed)"))
    assert not same_place(PARIS_FR, PARIS_TX)
    assert same_place(None, None) and not same_place(None, PARIS_FR)


# --- Detail window ---------------------------------------------------------------------------

TODAY, TOMORROW = date(2026, 12, 28), date(2026, 12, 29)


@pytest.fixture
def detail_app(qtbot, make_app, world, load_fixture):
    world["forecast"] = parse_forecast(
        load_fixture("forecast_detail_imperial.json"),
        ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2),
    )
    details = build_detail_window()
    qtbot.addWidget(details.window)
    widgets, controller = make_app(details=details)
    controller.load_weather(False)
    _wait_idle(qtbot, controller)
    return widgets, details, controller


def _click_at(controller, box) -> None:
    """Click the middle of a box. (The handle reads the click from the cursor, which offscreen
    test clicks don't move, so this goes in one step later.)"""
    x, y, width, height = box
    controller.click_details(round(x + width / 2), round(y + height / 2))


def _place_menu(controller) -> dict:
    """The place button's menu items by label (separators left out)."""
    return {item.text: item for item in controller.place_menu_items() if item.text}


def _pick(controller, label: str) -> None:
    items = _place_menu(controller)
    assert label in items, list(items)
    items[label].on_trigger()


def test_details_open_on_today_from_the_menu_in_place_of_the_card(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app

    _menu(controller)["Details…"].on_trigger()

    assert details.window.isVisible() and not widgets.window.isVisible()
    assert controller.state().detail_day is None
    assert details.window.windowTitle() == "desk-rain · Denver, US"
    assert not details.canvas.pixmap().isNull()


def test_clicking_a_day_shows_it(qtbot, detail_app) -> None:
    _, details, controller = detail_app
    controller.open_details(None)
    vm = to_detail_view_model(controller.state().view, None)
    size = details.canvas.size()
    layout = detail_layout(size.width(), size.height(), len(vm.days), len(vm.tiles))

    _click_at(controller, layout.days[1])
    assert controller.state().detail_day == TOMORROW

    _click_at(controller, layout.hero)  # not a day: nothing changes
    assert controller.state().detail_day == TOMORROW


def test_closing_or_minimising_the_details_brings_the_card_back(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app

    controller.open_details(None)
    details.window.close()
    qtbot.waitUntil(widgets.window.isVisible, timeout=2000)

    controller.open_details(None)
    assert not widgets.window.isVisible()
    details.window.showMinimized()
    qtbot.waitUntil(lambda: not details.window.isVisible(), timeout=2000)
    assert widgets.window.isVisible()
    assert not details.window.windowState() & Qt.WindowState.WindowMinimized  # opens normally


# The offscreen test screen is 800x600, smaller than the window's real minimum size: Qt would
# (rightly) squeeze a restored window to fit. These tests use a window that fits.
SMALL = QSize(300, 200)


def test_details_reopen_where_they_were_left(qtbot, detail_app, world) -> None:
    _, details, controller = detail_app
    details.window.setMinimumSize(SMALL)
    controller.open_details(None)
    window = details.window
    window.setGeometry(70, 60, 560, 420)

    window.close()
    controller.open_details(None)

    assert window.geometry() == QRect(70, 60, 560, 420)
    assert world["detail_geometry"] is not None


def test_minimising_keeps_the_last_normal_geometry(qtbot, detail_app, world) -> None:
    _, details, controller = detail_app
    details.window.setMinimumSize(SMALL)
    controller.open_details(None)
    details.window.setGeometry(80, 40, 540, 400)
    qtbot.waitUntil(lambda: world["detail_geometry"] is not None, timeout=2000)  # settled
    saved = world["detail_geometry"]

    details.window.showMinimized()
    qtbot.waitUntil(lambda: not details.window.isVisible(), timeout=2000)
    controller.open_details(None)

    assert world["detail_geometry"] == saved
    assert details.window.geometry() == QRect(80, 40, 540, 400)


def test_a_new_session_restores_the_saved_geometry(qtbot, detail_app, make_app) -> None:
    _, details, controller = detail_app
    details.window.setMinimumSize(SMALL)
    controller.open_details(None)
    details.window.setGeometry(90, 30, 580, 440)
    details.window.close()

    later = build_detail_window()
    later.window.setMinimumSize(SMALL)
    qtbot.addWidget(later.window)
    _, later_controller = make_app(details=later)
    later_controller.open_details(None)

    assert later.window.geometry() == QRect(90, 30, 580, 440)


def test_tray_toggle_closes_the_details(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app
    controller.open_details(None)

    controller.toggle_window()

    qtbot.waitUntil(widgets.window.isVisible, timeout=2000)
    assert not details.window.isVisible()


def test_place_menu_switches_saves_and_removes(qtbot, detail_app, world) -> None:
    _, details, controller = detail_app
    controller.open_details(None)
    assert list(_place_menu(controller)) == ["My location · Denver, US", "Search for a place…"]
    assert details.place_button.text().strip() == "Denver, US"  # the name, not "My location"

    controller.show_place(PARIS_FR)
    _wait_idle(qtbot, controller)
    assert details.place_button.text().strip() == "Paris, FR"
    assert _place_menu(controller)["Paris, FR"].checked

    _pick(controller, "Save Paris, FR to places")
    assert world["config"].places == (PARIS_FR,)
    assert details.place_button.text().strip() == "Paris, FR"  # still showing Paris

    _pick(controller, "My location")  # named only once it's the place on show
    _wait_idle(qtbot, controller)
    assert controller.state().view.searched_location is None
    assert details.place_button.text().strip() == "Denver, US"
    assert _place_menu(controller)["My location · Denver, US"].checked

    _pick(controller, "Paris, FR")
    _wait_idle(qtbot, controller)
    _pick(controller, "Remove Paris, FR from places")
    assert world["config"].places == ()


def test_place_menu_searches_in_the_window(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app
    controller.open_details(None)

    _pick(controller, "Search for a place…")
    assert details.search_field.isVisible() and not details.place_button.isVisible()
    qtbot.keyClicks(details.search_field, "Denver")
    qtbot.keyClick(details.search_field, Qt.Key.Key_Return)
    _wait_idle(qtbot, controller)

    assert details.place_button.isVisible() and not details.search_field.isVisible()
    assert controller.state().view.searched_location == DENVER
    assert not widgets.window.isVisible()  # searching here doesn't bring the card back


def test_window_controls(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app

    for button in (details.minimize_button, details.close_button):
        controller.open_details(None)
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(widgets.window.isVisible, timeout=2000)  # back to the card
        assert not details.window.isVisible()

    controller.open_details(None)
    qtbot.mouseClick(details.maximize_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(details.window.isMaximized, timeout=2000)
    assert details.maximize_button.toolTip() == "Restore"


def test_the_chosen_day_survives_a_refresh(qtbot, detail_app) -> None:
    _, _, controller = detail_app
    controller.open_details(1)

    controller.load_weather(True)
    _wait_idle(qtbot, controller)

    assert controller.state().detail_day == TOMORROW


def test_arrow_keys_step_through_days_and_escape_closes(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app
    controller.open_details(None)
    details.window.activateWindow()  # shortcuts only fire in the active window
    qtbot.waitUntil(details.window.isActiveWindow, timeout=2000)

    for key, expected in [
        (Qt.Key.Key_Right, TOMORROW),
        (Qt.Key.Key_Right, TOMORROW),  # already the last day
        (Qt.Key.Key_Left, TODAY),
    ]:
        qtbot.keyClick(details.window, key)
        assert controller.state().detail_day == expected
    qtbot.keyClick(details.window, Qt.Key.Key_Escape)
    assert not details.window.isVisible()
    qtbot.waitUntil(widgets.window.isVisible, timeout=2000)


def test_clicking_the_card_opens_the_details(qtbot, detail_app) -> None:
    widgets, details, controller = detail_app

    qtbot.mouseClick(widgets.handle, Qt.MouseButton.LeftButton)

    assert details.window.isVisible()
    assert controller.state().detail_day is None  # at rest the card shows no day columns


def test_a_drag_does_not_open_the_details(qtbot, detail_app, monkeypatch) -> None:
    widgets, details, _ = detail_app
    pointer = iter([(100, 100), (160, 130), (160, 130), (160, 130)])
    monkeypatch.setattr(card, "pointer_position", lambda: next(pointer, (160, 130)))

    qtbot.mouseClick(widgets.handle, Qt.MouseButton.LeftButton)

    assert widgets.was_dragged()
    assert not details.window.isVisible()


def test_scrubbing_the_clouds_does_not_pick_the_day_it_ends_on(
    qtbot, detail_app, monkeypatch
) -> None:
    _, details, controller = detail_app
    controller.open_details(None)
    size = details.canvas.size()
    layout = detail_layout(size.width(), size.height(), 2, 10)

    def click_between(pressed, released) -> None:
        """A press in the middle of one box, let go in the middle of another."""
        points = iter(
            [QPoint(round(x + w / 2), round(y + h / 2)) for x, y, w, h in (pressed, released)]
        )
        pointer = SimpleNamespace(pos=lambda: details.handle.mapToGlobal(next(points)))
        monkeypatch.setattr("desk_rain.gui.app.QCursor", pointer)
        qtbot.mouseClick(details.handle, Qt.MouseButton.LeftButton)

    click_between(layout.clouds.panel, layout.days[1])
    assert controller.state().detail_day is None
    click_between(layout.days[1], layout.days[1])  # an ordinary click still picks a day
    assert controller.state().detail_day == TOMORROW


# --- Notifications ---------------------------------------------------------------------------


def test_each_alert_is_sent_once(qtbot, app, world, alerts, forecast) -> None:
    _, controller = app
    stormy = replace(forecast.current, weather_code=95)
    world["forecast"] = replace(forecast, current=stormy)

    controller.load_weather(False)
    _wait_idle(qtbot, controller)
    controller.load_weather(True)
    _wait_idle(qtbot, controller)

    assert [alert.title for alert in alerts] == ["Severe weather"]


def test_no_alerts_when_notifications_are_off(qtbot, make_app, world, alerts, forecast) -> None:
    world["config"] = Config(notifications=False)
    world["forecast"] = replace(forecast, current=replace(forecast.current, weather_code=95))
    _, controller = make_app()

    controller.load_weather(False)
    _wait_idle(qtbot, controller)

    assert alerts == []


# --- Settings --------------------------------------------------------------------------------


def test_settings_save_applies_and_reloads(qtbot, app, world) -> None:
    widgets, controller = app
    controller.show_place(PARIS_FR)
    _wait_idle(qtbot, controller)

    controller.open_settings()
    widgets.window.findChild(QDialog).accept()  # unchanged: automatic location, imperial
    _wait_idle(qtbot, controller)

    assert any(call[0] == "save" for call in world["calls"])
    assert controller.state().view.searched_location is None  # back to the default


def test_keep_on_top_toggles_the_window_flag(qtbot, app, world) -> None:
    widgets, controller = app

    _menu(controller)["Keep on top"].on_trigger()

    assert world["config"].always_on_top is True
    assert widgets.window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert widgets.window.isVisible()
    assert _menu(controller)["Keep on top"].checked


def test_unreadable_config_is_reported_at_startup(qtbot, services) -> None:
    def broken():
        raise ConfigError("config.toml: unknown setting display.colour.")

    widgets = card.build_main_window()
    qtbot.addWidget(widgets.window)
    controller = create_controller(widgets, replace(services, load_config=broken), QThreadPool())

    assert controller.state().config == Config()
    assert controller.state().view.error == "config.toml: unknown setting display.colour."


# --- Window placement ------------------------------------------------------------------------


def test_window_starts_where_it_was_left(qtbot, make_app, world) -> None:
    world["position"] = (40, 50)
    widgets, _ = make_app()
    assert card.window_position(widgets) == (40, 50)


def test_window_snaps_to_a_nearby_corner_and_remembers_it(qtbot, app, world) -> None:
    widgets, _ = app
    left, top, _, _ = card.available_area(widgets)

    widgets.window.move(left + 5, top + 7)

    qtbot.waitUntil(lambda: world["position"] == (left + MARGIN, top + MARGIN), timeout=3000)
    assert card.window_position(widgets) == (left + MARGIN, top + MARGIN)


# --- Production wiring -----------------------------------------------------------------------


def test_production_services_fetch_through_the_cache(mock_api, load_fixture, http_client, tmp_path):
    ipinfo = mock_api.get(IPINFO_URL).respond(json=load_fixture("ipinfo_denver.json"))
    forecast = mock_api.get(FORECAST_URL).respond(
        json=load_fixture("forecast_detail_imperial.json")
    )
    air = mock_api.get(AIR_QUALITY_URL).respond(json=load_fixture("air_quality_denver.json"))
    services = production_services(
        http_client, tmp_path / "config.toml", tmp_path / "cache", tmp_path / "state"
    )

    first = services.fetch_report(Config(units=Units.METRIC), None, False)
    services.fetch_report(Config(units=Units.METRIC), None, False)
    services.fetch_report(Config(units=Units.METRIC), None, True)

    assert first.location.city == "Denver"
    assert first.air_quality.current.us_aqi == 54
    params = forecast.calls.last.request.url.params
    assert "temperature_unit" not in params  # metric
    # Whole days for the detail window: no forecast_hours, which would count from now.
    assert "forecast_hours" not in params and params["forecast_days"] == str(DAYS_FETCHED)
    # One cache hit, one bypass.
    assert (ipinfo.call_count, forecast.call_count, air.call_count) == (2, 2, 2)

    services.save_position((3, 4))
    assert services.load_position() == (3, 4)
