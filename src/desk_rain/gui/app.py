"""Desktop entry point: wiring, plus the controller that reacts to the user.

State lives in one immutable ``AppState`` held by the controller. Every change goes through
``set_state``, which also hands the new view model to the animation loop and the tray. Blocking
work runs on a single background thread (``run_in_background``), so requests never overlap
and the UI never freezes.
"""

import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import partial
from pathlib import Path

import httpx
from PySide6.QtCore import QByteArray, QPoint, Qt, QThreadPool, QTimer
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from desk_rain.core.air_quality import fetch_air_quality
from desk_rain.core.alerts import Alert, weather_alerts
from desk_rain.core.config import (
    Config,
    ConfigUpdates,
    load_config,
    save_config_updates,
    save_places,
)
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
from desk_rain.core.paths import default_cache_dir, default_config_path, default_state_dir
from desk_rain.core.service import get_report
from desk_rain.core.weather_client import fetch_forecast
from desk_rain.core.wiring import build_fetch_json
from desk_rain.gui import detail_window as details_window
from desk_rain.gui import main_window as card
from desk_rain.gui.animation import start_animation
from desk_rain.gui.background import run_in_background
from desk_rain.gui.card_painter import CARD_SIZE, day_column_at
from desk_rain.gui.detail_animation import start_detail_animation
from desk_rain.gui.detail_layout import Edge, box_at, detail_layout, edges_at
from desk_rain.gui.detail_view_model import DAYS_FETCHED, to_detail_view_model
from desk_rain.gui.detail_window import DetailWindowWidgets, build_detail_window
from desk_rain.gui.menu import SEPARATOR, MenuItem, fill_menu
from desk_rain.gui.placement import (
    Point,
    read_geometry,
    read_position,
    restore_position,
    snap_to_edges,
    write_geometry,
    write_position,
)
from desk_rain.gui.places import PlaceAction, PlaceChoice, place_choices, same_place
from desk_rain.gui.settings_dialog import build_settings_dialog, settings_updates
from desk_rain.gui.tray import build_tray, notify, show_on_tray
from desk_rain.gui.view_model import ViewState, to_view_model

SEARCH_RESULT_LIMIT = 5
SHUTDOWN_WAIT_MS = 2000
AUTO_REFRESH_MS = 10 * 60 * 1000  # matches the forecast cache lifetime
SETTLE_MS = 300  # after the window stops moving: snap to edges, remember the position

ABOUT_HTML = (
    "<b>desk-rain</b><br>A desktop weather card.<br><br>"
    'Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a> (CC BY 4.0).<br>'
    "Air quality: Copernicus Atmosphere Monitoring Service, via Open-Meteo.<br>"
    'Icons: <a href="https://github.com/basmilius/weather-icons">Meteocons</a> by Bas Milius (MIT).'
)


@dataclass(frozen=True, slots=True)
class Services:
    """Everything the controller needs from the outside world, as plain functions.

    Production wires these to the network and files; tests pass fakes.
    """

    load_config: Callable[[], Config]
    save_config: Callable[[ConfigUpdates], Config]
    save_places: Callable[[tuple[Location, ...]], Config]
    # (config, chosen place or None for the default, bypass cache?) -> report
    fetch_report: Callable[[Config, Location | None, bool], WeatherReport]
    search_places: Callable[[str], tuple[Location, ...]]
    load_position: Callable[[], Point | None]
    save_position: Callable[[Point], None]
    # The detail window's size, position and maximised state (Qt's saveGeometry bytes)
    load_detail_geometry: Callable[[], bytes | None]
    save_detail_geometry: Callable[[bytes], None]


@dataclass(frozen=True, slots=True)
class AppState:
    config: Config
    view: ViewState = ViewState()
    # Bumped on every request so a slow, outdated response can't overwrite a newer one.
    request_id: int = 0
    # Alerts already shown this session (see core.alerts), so each is shown once.
    notified: frozenset[str] = frozenset()
    # The day open in the detail window; None (or a day no longer forecast) means today.
    detail_day: date | None = None


@dataclass(frozen=True, slots=True)
class Controller:
    """The user actions, exposed so tests can drive them directly."""

    load_weather: Callable[[bool], None]  # bypass_cache
    search: Callable[[str], None]
    show_place: Callable[[Location | None], None]  # None: back to the default location
    save_current_place: Callable[[], None]
    forget_current_place: Callable[[], None]
    open_search: Callable[[], None]
    open_settings: Callable[[], None]
    open_details: Callable[[int | None], None]  # day index; None: today
    select_day: Callable[[int], None]
    click_card: Callable[[int, int], None]  # (x, y) within the card
    click_details: Callable[[int, int], None]  # (x, y) within the detail window
    place_menu_items: Callable[[], tuple[MenuItem, ...]]  # what the place button offers
    toggle_window: Callable[[], None]  # the tray icon's click: show or hide desk-rain
    menu_items: Callable[[], tuple[MenuItem, ...]]
    state: Callable[[], AppState]


def create_controller(
    widgets: card.MainWindowWidgets,
    services: Services,
    pool: QThreadPool,
    *,
    tray: QSystemTrayIcon | None = None,
    send_alert: Callable[[Alert], None] | None = None,
    quit_app: Callable[[], None] = QApplication.quit,
    auto_refresh_ms: int = AUTO_REFRESH_MS,
    details: DetailWindowWidgets | None = None,
) -> Controller:
    """Wire up the card and the detail window (built here unless passed in). ``send_alert``
    defaults to tray notifications (none without a tray)."""
    if send_alert is None:
        send_alert = partial(notify, tray) if tray is not None else (lambda _alert: None)
    try:
        initial_config, startup_error = services.load_config(), None
    except DeskRainError as exc:
        initial_config, startup_error = Config(), str(exc)
    holder = [AppState(config=initial_config, view=ViewState(error=startup_error))]
    animator = start_animation(
        widgets,
        to_view_model(holder[0].view),
        details_wanted=lambda: card.pointer_over(widgets) and not widgets.search_field.isVisible(),
    )
    details = details if details is not None else build_detail_window()
    detail_animator = start_detail_animation(details)

    def state() -> AppState:
        return holder[0]

    def set_state(new_state: AppState) -> None:
        holder[0] = new_state
        view_model = to_view_model(new_state.view)
        animator.show(view_model)
        detail_animator.show(to_detail_view_model(new_state.view, new_state.detail_day))
        refresh_place_button()
        if tray is not None:
            show_on_tray(tray, view_model)

    def update_view(**changes) -> None:
        set_state(replace(state(), view=replace(state().view, **changes)))

    def start_request() -> int:
        current = state()
        request_id = current.request_id + 1
        set_state(replace(current, request_id=request_id, view=replace(current.view, busy=True)))
        return request_id

    def is_current(request_id: int) -> bool:
        return request_id == state().request_id

    def fail(request_id: int, message: str) -> None:
        if is_current(request_id):
            update_view(busy=False, error=message)

    def apply_config(config: Config) -> None:
        """Make the window match the desktop settings."""
        card.set_always_on_top(widgets, bool(config.always_on_top))
        animator.set_animated(config.animations is not False)
        detail_animator.set_animated(config.animations is not False)

    def save_settings(save: Callable[[], Config]) -> Config | None:
        try:
            config = save()
        except DeskRainError as exc:
            update_view(error=str(exc))
            return None
        set_state(replace(state(), config=config))
        apply_config(config)
        return config

    # --- Weather ----------------------------------------------------------------------------

    def load_weather(bypass_cache: bool = False) -> None:
        request_id = start_request()
        config, place = state().config, state().view.searched_location
        run_in_background(
            pool,
            widgets.window,
            partial(services.fetch_report, config, place, bypass_cache),
            on_success=partial(show_report, request_id),
            on_error=partial(fail, request_id),
        )

    def show_report(request_id: int, report: WeatherReport) -> None:
        if not is_current(request_id):
            return
        current = state()
        alerts = ()
        if current.config.notifications is not False:
            alerts = tuple(a for a in weather_alerts(report) if a.key not in current.notified)
        set_state(
            replace(
                current,
                view=replace(current.view, report=report, busy=False, error=None),
                notified=current.notified | {alert.key for alert in alerts},
            )
        )
        for alert in alerts:
            send_alert(alert)

    # --- Detail window ----------------------------------------------------------------------

    def forecast_days() -> tuple[date, ...]:
        report = state().view.report
        return tuple(day.day for day in report.forecast.daily) if report else ()

    def select_day(index: int) -> None:
        days = forecast_days()
        if 0 <= index < len(days):
            set_state(replace(state(), detail_day=days[index]))

    def step_day(step: int) -> None:
        days = forecast_days()
        current = state().detail_day
        index = days.index(current) if current in days else 0
        select_day(min(len(days) - 1, max(0, index + step)))

    def details_open() -> bool:
        return details.window.isVisible()

    def surface():
        """Whichever window is on show, to anchor dialogs and pop-ups to."""
        return details.window if details_open() else widgets.window

    def open_details(index: int | None = None) -> None:
        """Show the detail window (on ``index``'s day, or today) in place of the card."""
        if index is None:
            set_state(replace(state(), detail_day=None))
        else:
            select_day(index)
        if not details_open():
            # Where the user last left it; the first time, centred on the card's screen.
            saved = services.load_detail_geometry()
            if saved is None or not details.window.restoreGeometry(QByteArray(saved)):
                details_window.centre_on(details, card.available_area(widgets))
        details_window.reveal_details(details)
        widgets.window.hide()  # one view at a time: the card returns when the window goes
        detail_animator.redraw_now()  # no blank frame while the timer wakes up

    def close_details() -> None:
        details.window.hide()  # the window's visibility signal brings the card back

    def remember_details_geometry() -> None:
        """Save the window's size and place, unless it's minimised: Windows parks minimised
        windows far off screen, and the last normal geometry is the one worth keeping."""
        window = details.window
        if not window.windowState() & Qt.WindowState.WindowMinimized:
            services.save_detail_geometry(bytes(window.saveGeometry().data()))

    def on_details_settled() -> None:
        if details_open():
            remember_details_geometry()

    def on_details_visibility(visible: bool) -> None:
        if not visible:
            remember_details_geometry()  # however it closed: a last move may not be saved yet
            widgets.window.show()

    def on_details_state(window_state: Qt.WindowState) -> None:
        """Minimising the window puts the card back instead (and closes the window)."""
        if window_state & Qt.WindowState.WindowMinimized:
            # Leave the state change handler first; hiding from inside it confuses Windows.
            QTimer.singleShot(0, details.window, restore_and_close_details)

    def restore_and_close_details() -> None:
        close_details()
        window = details.window
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)

    def click_card(x: int, y: int) -> None:
        """A click on the card opens the details: of that day, when a day column was hit."""
        frame = animator.state()
        day_count = len(frame.view_model.daily)
        details_shown = frame.hover > 0.5  # the day columns are on the hover view
        index = day_column_at(x, y, day_count, CARD_SIZE.width()) if details_shown else None
        open_details(index)

    def on_card_clicked() -> None:
        if widgets.was_dragged():
            return
        position = widgets.handle.mapFromGlobal(QCursor.pos())
        click_card(position.x(), position.y())

    def click_details(x: int, y: int) -> None:
        """A click in the detail window selects the day under it, if any."""
        vm = detail_animator.state().view_model
        if vm is None:
            return
        size = details.canvas.size()
        layout = detail_layout(size.width(), size.height(), len(vm.days), len(vm.tiles))
        index = box_at(layout.days, x, y)
        if index is not None:
            select_day(index)

    def on_details_clicked() -> None:
        if detail_animator.release_clouds():
            return  # the end of a scrub, wherever the pointer is by now
        position = details.handle.mapFromGlobal(QCursor.pos())
        click_details(position.x(), position.y())

    def on_details_escape() -> None:
        if details.search_field.isVisible():
            details_window.hide_place_search(details)
        else:
            close_details()

    # --- Place menu -------------------------------------------------------------------------

    def place_menu_choices() -> tuple[tuple[PlaceChoice, ...], int]:
        current = state()
        report = current.view.report
        showing = current.view.searched_location
        home = report.location if report is not None and showing is None else None
        return place_choices(current.config.places, current_place(), home)

    def place_menu_items() -> tuple[MenuItem, ...]:
        """The place button's menu: places to switch to (the one on show ticked), then search
        and save/remove."""
        choices, current = place_menu_choices()
        return tuple(
            (
                SEPARATOR
                if choice.label is None
                else MenuItem(
                    choice.label,
                    partial(run_place_choice, choice),
                    checked=index == current if choice.action is PlaceAction.SHOW else None,
                )
            )
            for index, choice in enumerate(choices)
        )

    def run_place_choice(choice: PlaceChoice) -> None:
        if choice.action is PlaceAction.SHOW:
            show_place(choice.place)
        elif choice.action is PlaceAction.SEARCH:
            details_window.show_place_search(details)
        elif choice.action is PlaceAction.SAVE:
            save_current_place()
        elif choice.action is PlaceAction.REMOVE:
            forget_current_place()

    def refresh_place_button() -> None:
        """Name the place on show: a searched or saved place, or where "My location" turned out
        to be. Until the first report arrives there's no name yet."""
        report = state().view.report
        place = current_place() or (report.location if report is not None else None)
        details_window.show_place_name(
            details, location_display_name(place) if place is not None else "My location"
        )

    # --- Borderless window: moving and resizing ---------------------------------------------

    last_move_press = [-1.0]  # when the sky was last pressed, to spot a double-click

    def on_details_pressed() -> None:
        """A press by an edge resizes the window, and one on the open sky at the top moves it
        (twice quickly: maximise or restore). The system takes over the drag from there. One on
        the cloud panel plays or scrubs it."""
        window = details.window
        pointer = details.handle.mapFromGlobal(QCursor.pos())
        x, y, width, height = (
            pointer.x(),
            pointer.y(),
            details.handle.width(),
            details.handle.height(),
        )
        edges = frozenset() if window.isMaximized() else edges_at(x, y, width, height)
        vm = detail_animator.state().view_model
        day_count, tile_count = (len(vm.days), len(vm.tiles)) if vm is not None else (0, 0)
        on_sky = box_at((detail_layout(width, height, day_count, tile_count).drag,), x, y) == 0
        if edges:
            window.windowHandle().startSystemResize(_qt_edges(edges))
        elif on_sky:
            now = time.monotonic()
            if now - last_move_press[0] < QApplication.doubleClickInterval() / 1000:
                last_move_press[0] = -1.0
                details_window.toggle_maximized(details)
                return
            last_move_press[0] = now
            window.windowHandle().startSystemMove()
        else:
            detail_animator.press_clouds(x, y)
            return
        details.handle.setDown(False)  # the system ate the release: don't leave it pressed

    # --- Places -----------------------------------------------------------------------------

    def open_search() -> None:
        if details_open():
            details_window.show_place_search(details)
        else:
            card.show_search(widgets)

    def search(text: str) -> None:
        place_name = text.strip()
        if not place_name:
            return
        card.hide_search(widgets)
        details_window.hide_place_search(details)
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
        update_view(busy=False)
        if len(matches) == 1:
            show_place(matches[0])
            return
        # Several places share the name (e.g. "Springfield"): let the user pick one.
        anchor = surface()
        chooser = QMenu(anchor)
        for match in matches:
            chooser.addAction(location_display_name(match), partial(show_place, match))
        offset = QPoint(24, 56) if anchor is details.window else QPoint(14, 14)
        chooser.popup(anchor.mapToGlobal(offset))

    def show_place(location: Location | None) -> None:
        card.hide_search(widgets)
        details_window.hide_place_search(details)
        widgets.search_field.clear()
        details.search_field.clear()
        update_view(searched_location=location)
        load_weather()

    def current_place() -> Location | None:
        """The place on show, once its report has arrived (it has the nicest name)."""
        view = state().view
        if view.searched_location is None:
            return None
        if view.report is not None and same_place(view.report.location, view.searched_location):
            return view.report.location
        return view.searched_location

    def save_current_place() -> None:
        place = current_place()
        saved = state().config.places
        if place is not None and not any(same_place(place, p) for p in saved):
            save_settings(partial(services.save_places, (*saved, place)))

    def forget_current_place() -> None:
        place = current_place()
        remaining = tuple(p for p in state().config.places if not same_place(place, p))
        save_settings(partial(services.save_places, remaining))

    # --- Settings ---------------------------------------------------------------------------

    def open_settings() -> None:
        if not details_open():
            card.reveal(widgets)
        dialog, read_choice = build_settings_dialog(surface(), state().config)

        def save() -> None:
            config = save_settings(partial(services.save_config, settings_updates(read_choice())))
            if config is not None:
                show_place(None)  # the (possibly new) default location, in the (new) units

        dialog.accepted.connect(save)
        dialog.open()  # window-modal but non-blocking, so the event loop keeps running

    def set_always_on_top(on_top: bool) -> None:
        save_settings(partial(services.save_config, {("desktop", "always_on_top"): on_top}))

    def show_about() -> None:
        QMessageBox.about(surface(), "About desk-rain", ABOUT_HTML)

    # --- Menu -------------------------------------------------------------------------------

    def menu_items() -> tuple[MenuItem, ...]:
        current = state()
        showing = current.view.searched_location
        place = current_place()
        is_saved = place is not None and any(same_place(place, p) for p in current.config.places)

        places = [MenuItem("My location", partial(show_place, None), checked=showing is None)]
        places += [
            MenuItem(
                location_display_name(saved),
                partial(show_place, saved),
                checked=same_place(saved, showing),
            )
            for saved in current.config.places
        ]
        if place is not None:
            name = location_display_name(place)
            places += [
                SEPARATOR,
                (
                    MenuItem(f"Remove {name}", forget_current_place)
                    if is_saved
                    else MenuItem(f"Save {name}", save_current_place)
                ),
            ]

        visible = widgets.window.isVisible() or details_open()
        window_items = [MenuItem("Hide" if visible else "Show", toggle_window)] if tray else []
        return (
            MenuItem("Details…", partial(open_details, None)),
            MenuItem("Refresh", partial(load_weather, True), shortcut_hint="F5"),
            MenuItem("Search for a place…", open_search),
            MenuItem("Places", children=tuple(places)),
            SEPARATOR,
            MenuItem(
                "Keep on top",
                partial(set_always_on_top, not current.config.always_on_top),
                checked=bool(current.config.always_on_top),
            ),
            MenuItem("Settings…", open_settings),
            MenuItem("About desk-rain", show_about),
            SEPARATOR,
            *window_items,
            MenuItem("Quit desk-rain", quit_app),
        )

    def toggle_window() -> None:
        if details_open():
            close_details()  # back to the card
        elif widgets.window.isVisible():
            widgets.window.hide()
        else:
            card.reveal(widgets)

    # --- Window placement -------------------------------------------------------------------

    settle_timer = QTimer(widgets.window, singleShot=True, interval=SETTLE_MS)

    def settle() -> None:
        """After a move: snap neatly to nearby edges, and remember the spot."""
        if widgets.handle.isDown() or card.primary_button_down():
            settle_timer.start()  # still dragging
            return
        size = (widgets.window.width(), widgets.window.height())
        position = card.window_position(widgets)
        snapped = snap_to_edges(position, size, card.available_area(widgets))
        if snapped != position:
            card.glide_to(widgets, snapped)  # the move restarts this timer, which then saves
        else:
            services.save_position(position)

    def place_window() -> None:
        size = (widgets.window.width(), widgets.window.height())
        widgets.window.move(
            QPoint(*restore_position(services.load_position(), size, card.screen_areas()))
        )
        widgets.window.winId()  # create the native window now, so its move signals exist
        handle = widgets.window.windowHandle()
        handle.xChanged.connect(settle_timer.start)
        handle.yChanged.connect(settle_timer.start)

    # --- Signals ----------------------------------------------------------------------------

    settle_timer.timeout.connect(settle)
    widgets.menu.aboutToShow.connect(lambda: fill_menu(widgets.menu, menu_items()))
    widgets.handle.customContextMenuRequested.connect(
        lambda position: widgets.menu.popup(widgets.handle.mapToGlobal(position))
    )
    widgets.search_field.returnPressed.connect(lambda: search(widgets.search_field.text()))
    escape = QShortcut(QKeySequence(QKeySequence.StandardKey.Cancel), widgets.search_field)
    escape.activated.connect(lambda: card.hide_search(widgets))
    refresh = QShortcut(QKeySequence(QKeySequence.StandardKey.Refresh), widgets.window)
    refresh.activated.connect(partial(load_weather, True))
    widgets.handle.clicked.connect(on_card_clicked)
    details.handle.clicked.connect(on_details_clicked)
    details.handle.customContextMenuRequested.connect(
        lambda position: widgets.menu.popup(details.handle.mapToGlobal(position))
    )
    details.handle.pressed.connect(on_details_pressed)
    details.place_menu.aboutToShow.connect(
        lambda: fill_menu(details.place_menu, place_menu_items())
    )
    details.search_field.returnPressed.connect(lambda: search(details.search_field.text()))
    details.minimize_button.clicked.connect(close_details)  # "minimising" goes back to the card
    details.maximize_button.clicked.connect(partial(details_window.toggle_maximized, details))
    details.close_button.clicked.connect(close_details)
    details.window.winId()  # create the native window now, so its signals exist
    details_window.round_corners(details)
    details.window.windowHandle().visibleChanged.connect(on_details_visibility)
    details.window.windowHandle().windowStateChanged.connect(on_details_state)
    details.window.windowHandle().windowStateChanged.connect(
        lambda _: details_window.show_window_state(details)
    )
    # Remember the window's geometry once a move, resize or maximise has settled.
    details_settle = QTimer(details.window, singleShot=True, interval=SETTLE_MS)
    details_settle.timeout.connect(on_details_settled)
    for changed in ("xChanged", "yChanged", "widthChanged", "heightChanged", "windowStateChanged"):
        getattr(details.window.windowHandle(), changed).connect(details_settle.start)
    for keys, action in (
        (QKeySequence.StandardKey.Cancel, on_details_escape),
        (QKeySequence.StandardKey.Refresh, partial(load_weather, True)),
        (Qt.Key.Key_Left, partial(step_day, -1)),
        (Qt.Key.Key_Right, partial(step_day, 1)),
    ):
        QShortcut(QKeySequence(keys), details.window).activated.connect(action)
    if tray is not None:
        tray.activated.connect(
            lambda reason: (
                toggle_window() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
            )
        )
    auto_refresh = QTimer(widgets.window, interval=auto_refresh_ms)
    auto_refresh.timeout.connect(partial(load_weather, False))
    auto_refresh.start()

    place_window()
    apply_config(initial_config)
    set_state(state())  # paint the initial view
    return Controller(
        load_weather,
        search,
        show_place,
        save_current_place,
        forget_current_place,
        open_search,
        open_settings,
        open_details,
        select_day,
        click_card,
        click_details,
        place_menu_items,
        toggle_window,
        menu_items,
        state,
    )


_QT_EDGES = {
    Edge.LEFT: Qt.Edge.LeftEdge,
    Edge.TOP: Qt.Edge.TopEdge,
    Edge.RIGHT: Qt.Edge.RightEdge,
    Edge.BOTTOM: Qt.Edge.BottomEdge,
}


def _qt_edges(edges: frozenset[Edge]) -> Qt.Edge:
    combined = Qt.Edge(0)
    for edge in edges:
        combined |= _QT_EDGES[edge]
    return combined


def production_services(
    http_client: httpx.Client, config_path: Path, cache_dir: Path, state_dir: Path
) -> Services:
    cached = build_fetch_json(http_client, cache_dir=cache_dir)
    uncached = build_fetch_json(http_client, cache_dir=cache_dir, read_cached=False)

    def fetch_report(config: Config, place: Location | None, bypass_cache: bool) -> WeatherReport:
        fetch_json = uncached if bypass_cache else cached
        locate = (
            (lambda: place)
            if place
            else resolve_location_source(
                fetch_json, city=config.city, latitude=config.latitude, longitude=config.longitude
            )
        )
        # Whole days, hourly and daily, for the detail window. The card shows the start of it:
        # the next 12 hours (also used by the "rain soon" alert) and 5 days.
        units = config.units or Units.IMPERIAL
        query = ForecastQuery(units, daily_days=DAYS_FETCHED, hourly_days=DAYS_FETCHED)
        return get_report(
            locate,
            partial(fetch_forecast, fetch_json),
            query,
            fetch_air_quality=partial(fetch_air_quality, fetch_json),
        )

    position_path = state_dir / "window.json"
    detail_geometry_path = state_dir / "details.json"
    return Services(
        load_config=partial(load_config, config_path),
        save_config=partial(save_config_updates, config_path),
        save_places=partial(save_places, config_path),
        fetch_report=fetch_report,
        search_places=partial(search_places, cached, limit=SEARCH_RESULT_LIMIT),
        load_position=partial(read_position, position_path),
        save_position=partial(write_position, position_path),
        load_detail_geometry=partial(read_geometry, detail_geometry_path),
        save_detail_geometry=partial(write_geometry, detail_geometry_path),
    )


def main(argv: Sequence[str] | None = None) -> int:
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("desk-rain")
    app.setQuitOnLastWindowClosed(False)  # hiding the card to the tray isn't quitting
    # One worker thread: requests run in order, and the shared client/cache never race.
    pool = QThreadPool()
    pool.setMaxThreadCount(1)

    http_client = create_http_client()
    try:
        widgets = card.build_main_window()
        services = production_services(
            http_client, default_config_path(), default_cache_dir(), default_state_dir()
        )
        controller = create_controller(widgets, services, pool, tray=build_tray(widgets.menu))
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
