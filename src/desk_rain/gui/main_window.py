"""The borderless weather card: builds its widgets and offers small helpers to drive them.
No behaviour: the controller in ``app.py`` connects the signals.

Layers, bottom to top, all in one grid cell:
- ``canvas``: a label showing each animation frame (see ``card_painter``).
- ``handle``: a transparent button over everything. Pressing it drags the window, and
  right-clicking it opens the menu. A button has signals for both (``pressed``/``released``,
  ``customContextMenuRequested``), so no Qt subclass is needed.
- ``search_field``: shown at the top only while searching.
"""

import ctypes
import sys
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QMenu, QPushButton, QWidget

from desk_rain.gui.card_painter import CARD_SIZE
from desk_rain.gui.icons import icon_as_qicon
from desk_rain.gui.placement import Point, Rect

_BASE_FLAGS = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool  # Tool: no taskbar button
DRAG_FOLLOW_MS = 8  # how often the card catches up with the pointer while dragged (~120 Hz)
CLICK_SLOP = 4  # pixels the pointer may move between press and release and still be a click

_SEARCH_STYLE = """
QLineEdit {
    margin: 12px 14px 0 14px;
    padding: 6px 10px;
    border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 90);
    background: rgba(20, 28, 40, 200);
    color: white;
    selection-background-color: rgba(255, 255, 255, 80);
    font-size: 13px;
}
"""


@dataclass(frozen=True, slots=True)
class MainWindowWidgets:
    window: QWidget
    canvas: QLabel
    handle: QPushButton
    search_field: QLineEdit
    menu: QMenu  # filled by the controller each time it opens; the tray shares it
    # Whether the last press of ``handle`` moved the card. The button's ``clicked`` fires
    # after a drag too, so a click handler checks this first.
    was_dragged: Callable[[], bool]


def build_main_window() -> MainWindowWidgets:
    window = QWidget(None, _BASE_FLAGS)
    window.setWindowTitle("desk-rain")
    window.setWindowIcon(icon_as_qicon("partly-cloudy-day"))
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # rounded corners
    window.setFixedSize(CARD_SIZE)

    canvas = QLabel()
    canvas.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    handle = QPushButton()
    handle.setFlat(True)
    handle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    handle.setStyleSheet("QPushButton { background: transparent; border: none; }")
    handle.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    handle.setCursor(Qt.CursorShape.OpenHandCursor)
    handle.setToolTip("Click for details · Drag to move · Right-click for options")
    was_dragged = _enable_dragging(window, handle)

    search_field = QLineEdit(placeholderText="Search for a place, then press Enter")
    search_field.setStyleSheet(_SEARCH_STYLE)
    search_field.setClearButtonEnabled(True)
    search_field.hide()

    layout = QGridLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(canvas, 0, 0)
    layout.addWidget(handle, 0, 0)
    layout.addWidget(search_field, 0, 0, Qt.AlignmentFlag.AlignTop)

    return MainWindowWidgets(window, canvas, handle, search_field, QMenu(window), was_dragged)


def show_frame(widgets: MainWindowWidgets, frame: QPixmap) -> None:
    widgets.canvas.setPixmap(frame)


def set_always_on_top(widgets: MainWindowWidgets, on_top: bool) -> None:
    window = widgets.window
    if bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) == on_top:
        return
    was_visible = window.isVisible()
    flags = _BASE_FLAGS | Qt.WindowType.WindowStaysOnTopHint if on_top else _BASE_FLAGS
    window.setWindowFlags(flags)  # this hides the window, so show it again
    if was_visible:
        window.show()


def show_search(widgets: MainWindowWidgets) -> None:
    reveal(widgets)
    widgets.search_field.show()
    widgets.search_field.selectAll()
    widgets.search_field.setFocus()


def hide_search(widgets: MainWindowWidgets) -> None:
    widgets.search_field.hide()


def reveal(widgets: MainWindowWidgets) -> None:
    widgets.window.show()
    widgets.window.raise_()
    widgets.window.activateWindow()  # so typing reaches the search field


def pointer_over(widgets: MainWindowWidgets) -> bool:
    return widgets.window.isVisible() and widgets.window.frameGeometry().contains(QCursor.pos())


def glide_to(widgets: MainWindowWidgets, position: Point) -> None:
    """Ease the window to ``position``, e.g. when it snaps into a corner."""
    animation = QPropertyAnimation(widgets.window, b"pos", widgets.window)
    animation.setDuration(180)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.setEndValue(QPoint(*position))
    animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


def window_position(widgets: MainWindowWidgets) -> Point:
    return widgets.window.x(), widgets.window.y()


def available_area(widgets: MainWindowWidgets) -> Rect:
    """The usable area (without the taskbar) of the screen the window is on."""
    return _rect(widgets.window.screen().availableGeometry())


def screen_areas() -> tuple[Rect, ...]:
    """Usable areas of every screen, the primary screen first."""
    primary = QGuiApplication.primaryScreen()
    others = [screen for screen in QGuiApplication.screens() if screen is not primary]
    return tuple(_rect(screen.availableGeometry()) for screen in [primary, *others])


def primary_button_down() -> bool:
    """Whether the mouse button is still held, i.e. the user is mid-drag.

    During a native window drag Windows runs its own loop and Qt's idea of the button state
    can be stale, so ask the OS there. Elsewhere Qt's view is good enough.
    """
    if sys.platform == "win32":
        vk_lbutton = 0x01
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk_lbutton) & 0x8000)
    return bool(QGuiApplication.mouseButtons() & Qt.MouseButton.LeftButton)


def drag_target(pointer: Point, grab_offset: Point) -> Point:
    """Pure: where the window goes so the spot that was grabbed stays under the pointer."""
    return pointer[0] - grab_offset[0], pointer[1] - grab_offset[1]


def pointer_position() -> Point:
    position = QCursor.pos()
    return position.x(), position.y()


def is_drag(press: Point, release: Point) -> bool:
    """Pure: whether the pointer moved far enough between press and release to be a drag."""
    return max(abs(release[0] - press[0]), abs(release[1] - press[1])) > CLICK_SLOP


def _enable_dragging(window: QWidget, handle: QPushButton) -> Callable[[], bool]:
    """Move the window with the pointer from press to release. Returns ``was_dragged``.

    The card follows the pointer itself rather than handing the drag to the OS
    (``startSystemMove``): on Windows that silently does nothing for a frameless, translucent
    tool window whose button holds the mouse grab. The button keeps the grab until release,
    so ``released`` always ends the drag, even if the pointer leaves the card.
    """
    grab_offset: list[Point | None] = [None]  # pointer minus window origin, while dragging
    pressed_at: list[Point] = [(0, 0)]
    dragged = [False]
    follow = QTimer(handle, interval=DRAG_FOLLOW_MS)
    follow.setTimerType(Qt.TimerType.PreciseTimer)

    def track() -> None:
        if grab_offset[0] is not None:
            window.move(QPoint(*drag_target(pointer_position(), grab_offset[0])))

    def start() -> None:
        pointer = pointer_position()
        pressed_at[0], dragged[0] = pointer, False
        grab_offset[0] = (pointer[0] - window.x(), pointer[1] - window.y())
        handle.setCursor(Qt.CursorShape.ClosedHandCursor)
        follow.start()

    def stop() -> None:
        follow.stop()
        dragged[0] = is_drag(pressed_at[0], pointer_position())
        if dragged[0]:
            track()  # land exactly where the button was released
        elif grab_offset[0] is not None:
            # Just a click: undo any jitter so the card stays exactly where it was.
            window.move(QPoint(*drag_target(pressed_at[0], grab_offset[0])))
        grab_offset[0] = None
        handle.setCursor(Qt.CursorShape.OpenHandCursor)

    follow.timeout.connect(track)
    handle.pressed.connect(start)
    handle.released.connect(stop)
    return lambda: dragged[0]


def _rect(geometry: QRect) -> Rect:
    return geometry.x(), geometry.y(), geometry.width(), geometry.height()
