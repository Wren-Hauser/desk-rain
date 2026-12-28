"""The detail window: a full-size view of the weather, one day at a time. Builds its widgets
and offers helpers to drive them; the controller in ``app.py`` connects the signals.

It's borderless and painted, like the card: the whole window is an animated sky with glass
panels over it (``detail_painter``). Layers, bottom to top, all in one grid cell:
- ``canvas``: a label showing each frame.
- ``handle``: a transparent button over everything. A press near an edge resizes the window,
  one on the open sky at the top moves it, and a click on a day selects it (positions are
  worked out from ``detail_layout``). It also opens the context menu.
- the header's real widgets: the place button (the place's name and a caret, opening
  ``place_menu``) or the search field in its place, and the window controls at the top right.
"""

import ctypes
import logging
import sys
from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from desk_rain.gui.detail_layout import (
    CONTROL_HEIGHT,
    CONTROL_WIDTH,
    HEADER_HEIGHT,
    HEADER_TOP,
    MARGIN,
    PICKER_WIDTH,
    minimum_height,
)
from desk_rain.gui.detail_view_model import TILE_BUILDERS
from desk_rain.gui.icons import icon_as_qicon
from desk_rain.gui.paint_kit import glyph_icon

logger = logging.getLogger(__name__)

DEFAULT_SIZE = QSize(1100, 900)  # centre_on shrinks it to fit smaller screens
MINIMUM_WIDTH = 900

_STYLE = """
QPushButton#place {
    background: transparent;
    color: white;
    border: none;
    border-radius: 10px;
    padding: 0 10px;
    font-size: 17px;
    font-weight: 600;
}
QPushButton#place:hover, QPushButton#place:open { background: rgba(255, 255, 255, 28); }
QPushButton#place::menu-indicator { image: none; width: 0; }
QLineEdit {
    background: rgba(10, 16, 28, 120);
    color: white;
    border: 1px solid rgba(255, 255, 255, 70);
    border-radius: 12px;
    padding: 2px 14px;
    font-size: 15px;
    selection-background-color: rgba(255, 255, 255, 70);
}
QPushButton#control, QPushButton#close { background: transparent; border: none; }
QPushButton#control:hover { background: rgba(255, 255, 255, 30); }
QPushButton#control:pressed { background: rgba(255, 255, 255, 18); }
QPushButton#close:hover { background: rgb(196, 43, 28); }
QPushButton#close:pressed { background: rgb(160, 38, 26); }
QMenu {
    background: rgb(24, 32, 46);
    color: white;
    border: 1px solid rgba(255, 255, 255, 50);
    padding: 4px;
    font-size: 14px;
}
QMenu::item { padding: 6px 24px 6px 28px; border-radius: 6px; }
QMenu::item:selected { background: rgba(255, 255, 255, 40); }
QMenu::separator { height: 1px; background: rgba(255, 255, 255, 40); margin: 4px 8px; }
"""


@dataclass(frozen=True, slots=True)
class DetailWindowWidgets:
    window: QWidget
    canvas: QLabel
    handle: QPushButton
    place_button: QPushButton  # the place on show, with a caret: opens ``place_menu``
    place_menu: QMenu  # filled by the controller each time it opens
    search_field: QLineEdit  # shown in the place button's place while searching
    minimize_button: QPushButton
    maximize_button: QPushButton  # maximise or restore, whichever applies
    close_button: QPushButton


def build_detail_window() -> DetailWindowWidgets:
    window = QWidget(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
    window.setWindowTitle("desk-rain")
    window.setWindowIcon(icon_as_qicon("partly-cloudy-day"))
    window.setMinimumSize(MINIMUM_WIDTH, round(minimum_height(len(TILE_BUILDERS))))
    window.resize(DEFAULT_SIZE)
    window.setStyleSheet(_STYLE)

    canvas = QLabel()
    canvas.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    # Never ask for the last frame's size, so the window can shrink.
    canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
    canvas.setMinimumSize(1, 1)
    canvas.setStyleSheet("background: rgb(14, 20, 30);")  # until the first frame

    handle = QPushButton()
    handle.setFlat(True)
    handle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    handle.setStyleSheet("QPushButton { background: transparent; border: none; }")
    handle.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    handle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    place_menu = QMenu(window)
    place_button = QPushButton(objectName="place")
    place_button.setMenu(place_menu)  # opens the menu just below the button
    place_button.setIcon(glyph_icon("caret", 1.8))
    place_button.setIconSize(QSize(16, 16))
    place_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the caret after the name
    place_button.setFixedHeight(round(HEADER_HEIGHT))
    place_button.setCursor(Qt.CursorShape.PointingHandCursor)
    place_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    place_button.setAccessibleName("Place")
    place_button.setToolTip("Switch place")
    search_field = QLineEdit(placeholderText="Search for a place, then press Enter")
    search_field.setFixedSize(300, round(HEADER_HEIGHT))
    search_field.setClearButtonEnabled(True)
    search_field.hide()

    def control(name: str, glyph: str, tooltip: str) -> QPushButton:
        button = QPushButton(objectName=name)
        button.setIcon(glyph_icon(glyph))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(round(CONTROL_WIDTH), round(CONTROL_HEIGHT))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        return button

    minimize_button = control("control", "minimize", "Minimize to the card")
    maximize_button = control("control", "maximize", "Maximize")
    close_button = control("close", "close", "Close")

    header = QHBoxLayout()
    # Less the button's padding, so the name lines up with the text below it.
    header.setContentsMargins(round(MARGIN) - 12, round(HEADER_TOP), 0, 0)
    header.setSpacing(0)
    header.addWidget(place_button, 0, Qt.AlignmentFlag.AlignTop)
    header.addWidget(search_field, 0, Qt.AlignmentFlag.AlignTop)
    header.addStretch(1)
    controls = QHBoxLayout()
    controls.setContentsMargins(0, 0, 0, 0)
    controls.setSpacing(0)
    for button in (minimize_button, maximize_button, close_button):
        controls.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
    top = QHBoxLayout()
    top.setContentsMargins(0, 0, 0, 0)
    top.addLayout(header, 1)
    top.addLayout(controls)
    overlay = QVBoxLayout()
    overlay.addLayout(top)
    overlay.addStretch(1)

    grid = QGridLayout(window)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.addWidget(canvas, 0, 0)
    grid.addWidget(handle, 0, 0)
    grid.addLayout(overlay, 0, 0)
    return DetailWindowWidgets(
        window,
        canvas,
        handle,
        place_button,
        place_menu,
        search_field,
        minimize_button,
        maximize_button,
        close_button,
    )


def show_place_name(widgets: DetailWindowWidgets, name: str) -> None:
    """Label the place button, eliding a name too long for the header."""
    button = widgets.place_button
    room = round(PICKER_WIDTH) - 50  # less padding and the caret
    elided = QFontMetrics(button.font()).elidedText(name, Qt.TextElideMode.ElideRight, room)
    button.setText(f"{elided} ")  # the space keeps the caret off the name
    button.setToolTip(name)


def show_window_state(widgets: DetailWindowWidgets) -> None:
    """Swap the maximise button between maximise and restore to match the window."""
    maximized = widgets.window.isMaximized()
    widgets.maximize_button.setIcon(glyph_icon("restore" if maximized else "maximize"))
    widgets.maximize_button.setToolTip("Restore" if maximized else "Maximize")


def toggle_maximized(widgets: DetailWindowWidgets) -> None:
    if widgets.window.isMaximized():
        widgets.window.showNormal()
    else:
        widgets.window.showMaximized()


def show_place_search(widgets: DetailWindowWidgets) -> None:
    widgets.place_button.hide()
    widgets.search_field.show()
    widgets.search_field.selectAll()
    widgets.search_field.setFocus()


def hide_place_search(widgets: DetailWindowWidgets) -> None:
    widgets.search_field.hide()
    widgets.place_button.show()


def reveal_details(widgets: DetailWindowWidgets) -> None:
    window = widgets.window
    window.show()
    window.raise_()
    window.activateWindow()


def centre_on(widgets: DetailWindowWidgets, area: tuple[int, int, int, int]) -> None:
    """Centre the window in a screen area (x, y, width, height), shrinking it to fit."""
    x, y, width, height = area
    window = widgets.window
    size = DEFAULT_SIZE.boundedTo(QSize(width, height)).expandedTo(window.minimumSize())
    window.resize(size)
    window.move(x + (width - size.width()) // 2, y + (height - size.height()) // 2)


def round_corners(widgets: DetailWindowWidgets) -> None:
    """Windows 11: round the borderless window's corners like other windows (and give it the
    system's thin outline). Elsewhere, or on older Windows, this does nothing."""
    if sys.platform != "win32":
        return
    dwmwa_window_corner_preference, dwmwcp_round = 33, 2
    try:
        hwnd = int(widgets.window.winId())
        preference = ctypes.c_int(dwmwcp_round)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            dwmwa_window_corner_preference,
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
    except (AttributeError, OSError) as exc:  # no DWM: square corners it is
        logger.debug("Couldn't round the window's corners: %s", exc)
