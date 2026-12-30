"""The detail window's animation loop, built like ``animation``: one frozen record in a
single-cell holder, worked forward by a timer.

Each tick draws the sky for the current time under a cached foreground (panels and text, only
redrawn when the view model or window size changes). Picking another day or place cross-fades
the old sky and foreground into the new ones. Window size and pointer position are polled, so
no event handler (and no Qt subclass) is needed. While the window is hidden the loop idles.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap

from desk_rain.gui.animation import (
    FRAME_MS,
    HIDDEN_MS,
    STILL_FRAME_MS,
    STILL_TIME,
    frame_interval,
)
from desk_rain.gui.cloud_painter import CloudFrame
from desk_rain.gui.cloud_player import (
    CloudPlayer,
    advance,
    position_at,
    scrub_to,
    shown_position,
    toggle_playing,
)
from desk_rain.gui.cloud_scene import moment_at, nearest_hour
from desk_rain.gui.detail_layout import CloudBoxes, Edge, box_at, detail_layout, edges_at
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
MAX_STEP_SECONDS = 0.25  # after a stall, the cloud player carries on rather than leaping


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
    clouds: CloudPlayer = field(default_factory=CloudPlayer)
    clouds_pressed: bool = False  # the mouse button went down on the cloud panel
    last_tick: float = 0.0


@dataclass(frozen=True, slots=True)
class DetailAnimator:
    show: Callable[[DetailViewModel], None]
    set_animated: Callable[[bool], None]
    state: Callable[[], DetailFrameState]
    redraw_now: Callable[[], None]  # e.g. right after the window opens
    press_clouds: Callable[[float, float], bool]  # play or scrub; False if it's not on the panel
    release_clouds: Callable[[], bool]  # whether the press being released was on the panel


def cross_fade_progress(started: float, now: float) -> float:
    """Pure: 0 -> 1 over ``CROSS_FADE_SECONDS``, eased in and out (smoothstep)."""
    linear = min(1.0, max(0.0, (now - started) / CROSS_FADE_SECONDS))
    return linear * linear * (3 - 2 * linear)


def wants_cross_fade(old: DetailViewModel | None, new: DetailViewModel) -> bool:
    """Pure: fade when the user moves to another day or place, not on a routine refresh."""
    if old is None or not old.days:
        return False
    return (old.selected_day, old.location) != (new.selected_day, new.location)


def window_frame_interval(spec: SceneSpec, *, fading: bool, moving_clouds: bool = False) -> int:
    """Pure: milliseconds between frames: quick during a cross-fade or while the cloud panel is
    scrubbed or played, then by the weather."""
    if fading:
        return CROSS_FADE_FRAME_MS
    if moving_clouds:
        return FRAME_MS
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


def pointer_cursor(edges: frozenset[Edge], over_target: bool) -> Qt.CursorShape:
    """Pure: resize arrows by an edge, a pointing hand over a day or the clouds, else the arrow."""
    if edges:
        return _RESIZE_CURSORS[edges]
    return Qt.CursorShape.PointingHandCursor if over_target else Qt.CursorShape.ArrowCursor


def start_detail_animation(
    widgets: DetailWindowWidgets, mouse_held: Callable[[], bool] | None = None
) -> DetailAnimator:
    """Start redrawing the window's canvas. ``mouse_held`` says whether the left button is
    down (tests pass their own)."""
    mouse_held = mouse_held or _left_button_held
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
        now = seconds()
        if vm is None or not widgets.window.isVisible():
            timer.setInterval(HIDDEN_MS)
            # Opened again later, the clouds start from now rather than where they were left.
            fresh = CloudPlayer(travel=state.clouds.travel)
            holder[0] = replace(state, clouds=fresh, clouds_pressed=False, last_tick=now)
            return
        elapsed = min(MAX_STEP_SECONDS, now - state.last_tick)
        state = replace(state, last_tick=now)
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
        over_clouds = (
            inside
            and bool(vm.clouds.hours)
            and box_at((layout.clouds.panel,), pointer.x(), pointer.y()) is not None
        )
        cursor = pointer_cursor(
            edges if resizable else frozenset(), hover_day is not None or over_clouds
        )
        if cursor != state.cursor:
            widgets.handle.setCursor(cursor)
            state = replace(state, cursor=cursor)
        if hover_day != state.hover_day:
            state = replace(state, hover_day=hover_day, dirty=True)

        player = state.clouds
        # Polled, so scrubbing carries on when the pointer strays off the panel or window.
        if state.clouds_pressed and not mouse_held():
            player = replace(player, scrubbing=False)
            state = replace(state, clouds_pressed=False)
        if player.scrubbing:
            player = scrub_to(player, vm.clouds, _track_position(vm, layout.clouds, pointer.x()))
        player = advance(player, vm.clouds, elapsed, animated=state.animated)
        if player != state.clouds:
            state = replace(state, clouds=player, dirty=True)
        moving_clouds = player.playing or player.scrubbing

        fade, progress = state.fade, 1.0
        if fade is not None:
            progress = cross_fade_progress(fade.started, now)
            if progress >= 1:
                state = replace(state, fade=None, dirty=True)

        if state.animated:
            fading = state.fade is not None
            intervals = [
                window_frame_interval(vm.scene, fading=fading, moving_clouds=moving_clouds)
            ]
            if vm.clouds.hours:  # it may be raining at the hour the panel shows
                shown = moment_at(vm.clouds.hours, shown_position(player, vm.clouds))
                intervals.append(window_frame_interval(nearest_hour(shown).scene, fading=False))
            timer.setInterval(min(intervals))
        elif moving_clouds:
            timer.setInterval(FRAME_MS)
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
                clouds=_cloud_frame(vm, layout.clouds, player),
            )
            widgets.canvas.setPixmap(frame)
        holder[0] = replace(state, dirty=False)

    def show(view_model: DetailViewModel) -> None:
        state = holder[0]
        if view_model == state.view_model:
            return
        fade, clouds = state.fade, state.clouds
        if wants_cross_fade(state.view_model, view_model):
            clouds = CloudPlayer(travel=clouds.travel)  # another day or place: start afresh
        visible = widgets.window.isVisible()
        if (
            state.animated
            and visible
            and state.foreground is not None
            and wants_cross_fade(state.view_model, view_model)
        ):
            fade = CrossFade(state.view_model.scene, state.foreground, seconds())
        holder[0] = replace(state, view_model=view_model, fade=fade, clouds=clouds, dirty=True)
        widgets.window.setWindowTitle(view_model.window_title)

    def set_animated(animated: bool) -> None:
        holder[0] = replace(holder[0], animated=animated, fade=None, dirty=True)

    def press_clouds(x: float, y: float) -> bool:
        state = holder[0]
        vm = state.view_model
        if vm is None or not vm.clouds.hours:
            return False
        size = widgets.canvas.size()
        boxes = detail_layout(size.width(), size.height(), len(vm.days), len(vm.tiles)).clouds
        if box_at((boxes.panel,), x, y) is None:
            return False
        if box_at((boxes.play,), x, y) is not None:
            player = toggle_playing(state.clouds, vm.clouds)
        else:
            player = scrub_to(state.clouds, vm.clouds, _track_position(vm, boxes, x))
        holder[0] = replace(state, clouds=player, clouds_pressed=True, dirty=True)
        timer.setInterval(FRAME_MS)  # respond now, even if the scene was still
        return True

    def release_clouds() -> bool:
        state = holder[0]
        player = replace(state.clouds, scrubbing=False)
        holder[0] = replace(state, clouds=player, clouds_pressed=False)
        return state.clouds_pressed

    timer.timeout.connect(tick)
    timer.start(HIDDEN_MS)
    return DetailAnimator(show, set_animated, lambda: holder[0], tick, press_clouds, release_clouds)


def _left_button_held() -> bool:
    return bool(QGuiApplication.mouseButtons() & Qt.MouseButton.LeftButton)


def _track_position(vm: DetailViewModel, boxes: CloudBoxes, x: float) -> float:
    left, _, width, _ = boxes.track
    return position_at(x, left, width, len(vm.clouds.hours))


def _cloud_frame(vm: DetailViewModel, boxes: CloudBoxes, player: CloudPlayer) -> CloudFrame | None:
    if not vm.clouds.hours:
        return None
    return CloudFrame(
        view=vm.clouds,
        boxes=boxes,
        position=shown_position(player, vm.clouds),
        follows_now=vm.clouds.is_today and player.position is None,
        playing=player.playing,
        travel=player.travel,
    )
