"""Desktop entry point: wiring, plus the controller that reacts to the user.

State lives in one immutable ``AppState`` held by the controller; every change goes through
``_set_state``, which also repaints the window from the pure view model. Blocking work runs on
a single background thread (``run_in_background``), so requests never overlap and the UI never
freezes.
"""

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

import httpx
from PySide6.QtCore import QPoint, QThreadPool
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMenu

from desk_rain.core.config import Config, ConfigUpdates, load_config, save_config_updates
from desk_rain.core.errors import DeskRainError
from desk_rain.core.geocoding import search_places
from desk_rain.core.http import create_http_client
from desk_rain.core.location import resolve_location_source
from desk_rain.core.models import (
    ForecastQuery,
    Location,
    Units,
    WeatherReport,
    location_display_name,
)
from desk_rain.core.paths import default_cache_dir, default_config_path
from desk_rain.core.service import get_report
from desk_rain.core.weather_client import fetch_forecast
from desk_rain.core.wiring import build_fetch_json
from desk_rain.gui.background import run_in_background
from desk_rain.gui.main_window import MainWindowWidgets, build_main_window, show_view_model
from desk_rain.gui.settings_dialog import build_settings_dialog, settings_updates
from desk_rain.gui.view_model import ViewState, to_view_model

SEARCH_RESULT_LIMIT = 5
SHUTDOWN_WAIT_MS = 2000


@dataclass(frozen=True, slots=True)
class Services:
    """Everything the controller needs from the outside world, as plain functions.

    Production wires these to the network and config file; tests pass fakes.
    """

    load_config: Callable[[], Config]
    save_config: Callable[[ConfigUpdates], Config]
    # (config, searched location or None for the default, bypass cache?) -> report
    fetch_report: Callable[[Config, Location | None, bool], WeatherReport]
    search_places: Callable[[str], tuple[Location, ...]]


@dataclass(frozen=True, slots=True)
class AppState:
    config: Config
    view: ViewState = ViewState()
    # Bumped on every request so a slow, outdated response can't overwrite a newer one.
    request_id: int = 0


@dataclass(frozen=True, slots=True)
class Controller:
    """The user actions, exposed so tests can drive them directly."""

    load_weather: Callable[[bool], None]  # bypass_cache
    search: Callable[[str], None]
    return_to_my_location: Callable[[], None]
    open_settings: Callable[[], None]
    state: Callable[[], AppState]


def create_controller(
    widgets: MainWindowWidgets, services: Services, pool: QThreadPool
) -> Controller:
    try:
        initial_config, startup_error = services.load_config(), None
    except DeskRainError as exc:
        initial_config, startup_error = Config(), str(exc)
    holder = [AppState(config=initial_config, view=ViewState(error=startup_error))]

    def state() -> AppState:
        return holder[0]

    def set_state(new_state: AppState) -> None:
        holder[0] = new_state
        show_view_model(widgets, to_view_model(new_state.view))

    def start_request() -> int:
        current = state()
        request_id = current.request_id + 1
        set_state(replace(current, request_id=request_id, view=replace(current.view, busy=True)))
        return request_id

    def is_current(request_id: int) -> bool:
        return request_id == state().request_id

    def fail(request_id: int, message: str) -> None:
        if is_current(request_id):
            set_state(replace(state(), view=replace(state().view, busy=False, error=message)))

    # --- Weather ----------------------------------------------------------------------------

    def load_weather(bypass_cache: bool = False) -> None:
        request_id = start_request()
        config, searched = state().config, state().view.searched_location
        run_in_background(
            pool,
            widgets.window,
            partial(services.fetch_report, config, searched, bypass_cache),
            on_success=partial(show_report, request_id),
            on_error=partial(fail, request_id),
        )

    def show_report(request_id: int, report: WeatherReport) -> None:
        if is_current(request_id):
            view = replace(state().view, report=report, busy=False, error=None)
            set_state(replace(state(), view=view))

    # --- Search -----------------------------------------------------------------------------

    def search(text: str) -> None:
        place_name = text.strip()
        if not place_name:
            return
        request_id = start_request()
        run_in_background(
            pool,
            widgets.window,
            partial(services.search_places, place_name),
            on_success=partial(offer_matches, request_id),
            on_error=partial(fail, request_id),
        )

    def offer_matches(request_id: int, matches: tuple[Location, ...]) -> None:
        if not is_current(request_id):
            return
        set_state(replace(state(), view=replace(state().view, busy=False)))
        if len(matches) == 1:
            show_location(matches[0])
            return
        # Several places share the name (e.g. "Springfield"): let the user pick one.
        menu = QMenu(widgets.window)
        for match in matches:
            menu.addAction(location_display_name(match), partial(show_location, match))
        field = widgets.search_field
        menu.popup(field.mapToGlobal(QPoint(0, field.height())))

    def show_location(location: Location | None) -> None:
        set_state(replace(state(), view=replace(state().view, searched_location=location)))
        load_weather()

    def return_to_my_location() -> None:
        widgets.search_field.clear()
        show_location(None)

    # --- Settings ---------------------------------------------------------------------------

    def open_settings() -> None:
        dialog, read_choice = build_settings_dialog(widgets.window, state().config)

        def save() -> None:
            try:
                config = services.save_config(settings_updates(read_choice()))
            except DeskRainError as exc:
                set_state(replace(state(), view=replace(state().view, error=str(exc))))
                return
            # Show the (possibly new) default location in the (possibly new) units.
            widgets.search_field.clear()
            set_state(
                replace(state(), config=config, view=replace(state().view, searched_location=None))
            )
            load_weather()

        dialog.accepted.connect(save)
        dialog.open()  # window-modal but non-blocking, so the event loop keeps running

    # --- Signals ----------------------------------------------------------------------------

    widgets.search_field.returnPressed.connect(lambda: search(widgets.search_field.text()))
    widgets.my_location_button.clicked.connect(return_to_my_location)
    widgets.refresh_button.clicked.connect(lambda: load_weather(True))
    widgets.settings_button.clicked.connect(open_settings)
    QShortcut(
        QKeySequence(QKeySequence.StandardKey.Refresh), widgets.window, lambda: load_weather(True)
    )

    set_state(state())  # paint the initial (empty) view
    return Controller(load_weather, search, return_to_my_location, open_settings, state)


def production_services(http_client: httpx.Client, config_path: Path, cache_dir: Path) -> Services:
    cached = build_fetch_json(http_client, cache_dir=cache_dir)
    uncached = build_fetch_json(http_client, cache_dir=cache_dir, read_cached=False)

    def fetch_report(
        config: Config, searched: Location | None, bypass_cache: bool
    ) -> WeatherReport:
        fetch_json = uncached if bypass_cache else cached
        locate = (
            (lambda: searched)
            if searched
            else resolve_location_source(
                fetch_json, city=config.city, latitude=config.latitude, longitude=config.longitude
            )
        )
        query = ForecastQuery(config.units or Units.IMPERIAL)
        return get_report(locate, partial(fetch_forecast, fetch_json), query)

    return Services(
        load_config=partial(load_config, config_path),
        save_config=partial(save_config_updates, config_path),
        fetch_report=fetch_report,
        search_places=partial(search_places, cached, limit=SEARCH_RESULT_LIMIT),
    )


def main(argv: Sequence[str] | None = None) -> int:
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("desk-rain")
    # One worker thread: requests run in order, and the shared client/cache never race.
    pool = QThreadPool()
    pool.setMaxThreadCount(1)

    http_client = create_http_client()
    try:
        widgets = build_main_window()
        services = production_services(http_client, default_config_path(), default_cache_dir())
        controller = create_controller(widgets, services, pool)
        widgets.window.show()
        controller.load_weather(False)
        return app.exec()
    finally:
        # Drop queued work and give an in-flight request a moment to finish. Close the client
        # only if it did: closing it under a running request makes that request crash.
        # Otherwise process exit cleans up.
        pool.clear()
        if pool.waitForDone(SHUTDOWN_WAIT_MS):
            http_client.close()


if __name__ == "__main__":
    raise SystemExit(main())
