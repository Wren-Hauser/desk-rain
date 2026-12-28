"""The animation loop: a timer that redraws the card and eases the hover transition.

Its only state (latest view model, hover amount, settings) lives in one frozen record in a
single-cell holder, like the controller's. Each tick works out the next state and asks the
painter for a frame.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import QElapsedTimer, Qt, QTimer

from desk_rain.gui.card_painter import CARD_SIZE, render_card
from desk_rain.gui.main_window import MainWindowWidgets, show_frame
from desk_rain.gui.scene import Precipitation, SceneSpec
from desk_rain.gui.view_model import ViewModel

FRAME_MS = 33  # ~30 fps: smooth falling rain and snow
CALM_FRAME_MS = 66  # ~15 fps: drifting clouds and twinkling stars don't need more
STILL_FRAME_MS = 100  # animations off: only watch for hover
HIDDEN_MS = 500  # window hidden: just wait to be shown
STILL_TIME = 2.0  # the moment a still (unanimated) scene is frozen at; rain is mid-fall
HOVER_SPEED = 9.0  # per second; ~0.3 s to cross-fade to the details


@dataclass(frozen=True, slots=True)
class FrameState:
    view_model: ViewModel
    hover: float = 0.0  # 0 at rest .. 1 details shown
    animated: bool = True
    dirty: bool = True  # a still frame needs redrawing


@dataclass(frozen=True, slots=True)
class Animator:
    show: Callable[[ViewModel], None]
    set_animated: Callable[[bool], None]
    state: Callable[[], FrameState]


def frame_interval(spec: SceneSpec) -> int:
    """Pure: milliseconds between frames. Fast motion needs 30 fps; a calm sky looks the same
    at half that, for half the CPU (most of it is Windows re-compositing the window)."""
    fast = spec.precipitation is not Precipitation.NONE or spec.thunder or abs(spec.wind) >= 0.3
    return FRAME_MS if fast else CALM_FRAME_MS


def next_hover(hover: float, target: float, seconds: float, *, animated: bool) -> float:
    """Pure: ease ``hover`` towards ``target``. Without animations it jumps straight there."""
    if not animated:
        return target
    return hover + (target - hover) * min(1.0, seconds * HOVER_SPEED)


def start_animation(
    widgets: MainWindowWidgets,
    view_model: ViewModel,
    *,
    details_wanted: Callable[[], bool],
) -> Animator:
    """Start redrawing ``widgets.canvas``. ``details_wanted`` says whether the hover view
    should show (pointer over the card, and not busy searching)."""
    holder = [FrameState(view_model)]
    clock = QElapsedTimer()
    clock.start()
    last_tick = [0.0]
    timer = QTimer(widgets.window)
    timer.setTimerType(Qt.TimerType.PreciseTimer)  # Windows' default timer can't hold 30 fps

    def tick() -> None:
        now = clock.elapsed() / 1000
        seconds, last_tick[0] = now - last_tick[0], now
        state = holder[0]
        hidden = not widgets.window.isVisible()
        if hidden and not state.dirty:
            timer.setInterval(HIDDEN_MS)  # nothing to see: idle, but keep the frame current
            return
        if hidden:
            timer.setInterval(HIDDEN_MS)
        elif state.animated:
            timer.setInterval(frame_interval(state.view_model.scene))
        else:
            timer.setInterval(STILL_FRAME_MS)

        hover = next_hover(
            state.hover, 1.0 if details_wanted() else 0.0, seconds, animated=state.animated
        )
        settled = abs(hover - state.hover) < 1e-3
        holder[0] = replace(state, hover=hover, dirty=False)
        # Still scenes are only redrawn when something changed.
        if state.animated or state.dirty or not settled:
            t = now if state.animated else STILL_TIME
            dpr = widgets.window.devicePixelRatioF()
            show_frame(widgets, render_card(state.view_model, t, hover, CARD_SIZE, dpr))

    def show(new_view_model: ViewModel) -> None:
        holder[0] = replace(holder[0], view_model=new_view_model, dirty=True)
        widgets.handle.setAccessibleName(new_view_model.summary)

    def set_animated(animated: bool) -> None:
        holder[0] = replace(holder[0], animated=animated, dirty=True)

    timer.timeout.connect(tick)
    timer.start(FRAME_MS)
    show(view_model)
    tick()  # draw the first frame now rather than after the first interval
    return Animator(show, set_animated, lambda: holder[0])
