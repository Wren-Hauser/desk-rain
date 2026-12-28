"""The detail window's animation loop, built like ``animation``: one frozen record in a
single-cell holder, worked forward by a timer.

Each tick draws the sky for the current time under a cached foreground (panels and text, only
redrawn when the view model or window size changes). Picking another day or place cross-fades
the old sky and foreground into the new ones. Window size and pointer position are polled, so
no event handler (and no Qt subclass) is needed. While the window is hidden the loop idles.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QCursor, QPixmap

from desk_rain.gui.animation import (
    FRAME_MS,
    HIDDEN_MS,
    STILL_FRAME_MS,
    STILL_TIME,
    frame_interval,
)
from desk_rain.gui.detail_layout import Edge, box_at, detail_layout, edges_at
from desk_rain.gui.detail_painter import busy_dot_position, render_foreground, render_frame
from desk_rain.gui.detail_view_model import DetailViewModel
from desk_rain.gui.detail_window import DetailWindowWidgets
from desk_rain.gui.scene import SceneSpec

CROSS_FADE_SECONDS = 0.45
CROSS_FADE_FRAME_MS = 16  # a smooth fade, for the moment it lasts
# A whole-window sky costs several times the card's per frame, so the window runs a little
# slower than the card: rain streaks are long enough to look smooth at 20 fps.
FAST_FRAME_MS = 50
CALM_FRAME_MS = 66


@dataclass(frozen=True, slots=True)
class CrossFade:
    scene: SceneSpec  # what is fading out
    foreground: QPixmap
    started: float  # seconds on the loop's clock


@dataclass(frozen=True, slots=True)
class DetailFrameState:
    view_model: DetailViewModel | None = None
    animated: bool = True
    dirty: bool = True  # something changed that a still frame must show
    foreground: QPixmap | None = None
    foreground_key: tuple | None = None  # what ``foreground`` was drawn for
    fade: CrossFade | None = None
    hover_day: int | None = None
    cursor: Qt.CursorShape = Qt.CursorShape.ArrowCursor


@dataclass(frozen=True, slots=True)
class DetailAnimator:
    show: Callable[[DetailViewModel], None]
    set_animated: Callable[[bool], None]
    state: Callable[[], DetailFrameState]
    redraw_now: Callable[[], None]  # e.g. right after the window opens


def cross_fade_progress(started: float, now: float) -> float:
    """Pure: 0 -> 1 over ``CROSS_FADE_SECONDS``, eased in and out (smoothstep)."""
    linear = min(1.0, max(0.0, (now - started) / CROSS_FADE_SECONDS))
    return linear * linear * (3 - 2 * linear)


def wants_cross_fade(old: DetailViewModel | None, new: DetailViewModel) -> bool:
    """Pure: fade when the user moves to another day or place, not on a routine refresh."""
    if old is None or not old.days:
        return False
    return (old.selected_day, old.location) != (new.selected_day, new.location)


def window_frame_interval(spec: SceneSpec, *, fading: bool) -> int:
    """Pure: milliseconds between frames: quick during a cross-fade, then by the weather."""
    if fading:
        return CROSS_FADE_FRAME_MS
    return FAST_FRAME_MS if frame_interval(spec) == FRAME_MS else CALM_FRAME_MS


_RESIZE_CURSORS = {
    frozenset({Edge.LEFT}): Qt.CursorShape.SizeHorCursor,
    frozenset({Edge.RIGHT}): Qt.CursorShape.SizeHorCursor,
    frozenset({Edge.TOP}): Qt.CursorShape.SizeVerCursor,
    frozenset({Edge.BOTTOM}): Qt.CursorShape.SizeVerCursor,
    frozenset({Edge.LEFT, Edge.TOP}): Qt.CursorShape.SizeFDiagCursor,
    frozenset({Edge.RIGHT, Edge.BOTTOM}): Qt.CursorShape.SizeFDiagCursor,
    frozenset({Edge.RIGHT, Edge.TOP}): Qt.CursorShape.SizeBDiagCursor,
    frozenset({Edge.LEFT, Edge.BOTTOM}): Qt.CursorShape.SizeBDiagCursor,
}


def pointer_cursor(edges: frozenset[Edge], over_day: bool) -> Qt.CursorShape:
    """Pure: resize arrows by an edge, a pointing hand over a day, else the arrow."""
    if edges:
        return _RESIZE_CURSORS[edges]
    return Qt.CursorShape.PointingHandCursor if over_day else Qt.CursorShape.ArrowCursor


def start_detail_animation(widgets: DetailWindowWidgets) -> DetailAnimator:
    holder = [DetailFrameState()]
    clock = QElapsedTimer()
    clock.start()
    timer = QTimer(widgets.window)
    timer.setTimerType(Qt.TimerType.PreciseTimer)

    def seconds() -> float:
        return clock.elapsed() / 1000

    def tick() -> None:
        state = holder[0]
        vm = state.view_model
        if vm is None or not widgets.window.isVisible():
            timer.setInterval(HIDDEN_MS)
            return
        now = seconds()
        size = widgets.canvas.size()
        dpr = widgets.window.devicePixelRatioF()
        layout = detail_layout(size.width(), size.height(), len(vm.days), len(vm.tiles))

        key = (vm, size.width(), size.height(), dpr)
        if key != state.foreground_key:
            foreground = render_foreground(vm, layout, size, dpr)
            state = replace(state, foreground=foreground, foreground_key=key, dirty=True)

        pointer = widgets.canvas.mapFromGlobal(QCursor.pos())
        inside = widgets.canvas.rect().contains(pointer)
        hover_day = box_at(layout.days, pointer.x(), pointer.y()) if inside else None
        resizable = inside and not widgets.window.isMaximized()
        edges = edges_at(pointer.x(), pointer.y(), size.width(), size.height())
        if edges and resizable:
            hover_day = None  # a press here resizes rather than picking the day
        cursor = pointer_cursor(edges if resizable else frozenset(), hover_day is not None)
        if cursor != state.cursor:
            widgets.handle.setCursor(cursor)
            state = replace(state, cursor=cursor)
        if hover_day != state.hover_day:
            state = replace(state, hover_day=hover_day, dirty=True)

        fade, progress = state.fade, 1.0
        if fade is not None:
            progress = cross_fade_progress(fade.started, now)
            if progress >= 1:
                state = replace(state, fade=None, dirty=True)

        if state.animated:
            timer.setInterval(window_frame_interval(vm.scene, fading=state.fade is not None))
        else:
            timer.setInterval(STILL_FRAME_MS)
        if state.animated or state.dirty or state.fade is not None or vm.busy:
            frame = render_frame(
                vm.scene,
                now if state.animated else STILL_TIME,
                state.foreground,
                size,
                dpr,
                previous=(fade.scene, fade.foreground) if state.fade is not None else None,
                progress=progress,
                hover=layout.days[hover_day] if hover_day is not None else None,
                busy_dot=busy_dot_position(layout) if vm.busy else None,
            )
            widgets.canvas.setPixmap(frame)
        holder[0] = replace(state, dirty=False)

    def show(view_model: DetailViewModel) -> None:
        state = holder[0]
        if view_model == state.view_model:
            return
        fade = state.fade
        visible = widgets.window.isVisible()
        if (
            state.animated
            and visible
            and state.foreground is not None
            and wants_cross_fade(state.view_model, view_model)
        ):
            fade = CrossFade(state.view_model.scene, state.foreground, seconds())
        holder[0] = replace(state, view_model=view_model, fade=fade, dirty=True)
        widgets.window.setWindowTitle(view_model.window_title)

    def set_animated(animated: bool) -> None:
        holder[0] = replace(holder[0], animated=animated, fade=None, dirty=True)

    timer.timeout.connect(tick)
    timer.start(HIDDEN_MS)
    return DetailAnimator(show, set_animated, lambda: holder[0], tick)
