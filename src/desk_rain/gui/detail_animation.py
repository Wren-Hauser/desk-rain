"""The detail window's redraw loop: animates the banner's sky, and repaints the chart only when
its data or size changes. Built like ``animation``: one frozen record in a single-cell holder.

Resizes are noticed by polling the label sizes on each tick, so no event handler (and no Qt
subclass) is needed. While the window is hidden the loop just idles.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import QElapsedTimer, QSize, Qt, QTimer

from desk_rain.gui.animation import HIDDEN_MS, STILL_FRAME_MS, STILL_TIME, frame_interval
from desk_rain.gui.detail_painter import render_banner, render_chart
from desk_rain.gui.detail_view_model import DetailViewModel
from desk_rain.gui.detail_window import DetailWindowWidgets, set_backdrop, show_details
from desk_rain.gui.scene import Rgb, backdrop_colour


@dataclass(frozen=True, slots=True)
class DetailFrameState:
    view_model: DetailViewModel | None = None
    animated: bool = True
    dirty: bool = True  # the view model changed: refill the widgets, redraw everything
    # What the current chart and banner were drawn for, so unchanged ones aren't redrawn.
    chart_key: tuple | None = None
    banner_size: QSize | None = None
    backdrop: Rgb | None = None


@dataclass(frozen=True, slots=True)
class DetailAnimator:
    show: Callable[[DetailViewModel], None]
    set_animated: Callable[[bool], None]
    state: Callable[[], DetailFrameState]
    redraw_now: Callable[[], None]  # e.g. right after the window opens


def start_detail_animation(widgets: DetailWindowWidgets) -> DetailAnimator:
    holder = [DetailFrameState()]
    clock = QElapsedTimer()
    clock.start()
    timer = QTimer(widgets.window)
    timer.setTimerType(Qt.TimerType.PreciseTimer)

    def tick() -> None:
        state = holder[0]
        vm = state.view_model
        if vm is None or not widgets.window.isVisible():
            timer.setInterval(HIDDEN_MS)
            return
        timer.setInterval(frame_interval(vm.scene) if state.animated else STILL_FRAME_MS)
        dpr = widgets.window.devicePixelRatioF()

        if state.dirty:
            show_details(widgets, vm)
            backdrop = backdrop_colour(vm.scene)
            if backdrop != state.backdrop:
                set_backdrop(widgets, backdrop)
            state = replace(state, dirty=False, backdrop=backdrop, chart_key=None, banner_size=None)

        banner_size = widgets.banner.size()
        if state.animated or banner_size != state.banner_size:
            t = clock.elapsed() / 1000 if state.animated else STILL_TIME
            widgets.banner.setPixmap(render_banner(vm, t, banner_size, dpr))
            state = replace(state, banner_size=banner_size)

        chart_size = widgets.chart.size()
        chart_key = (vm.hours, vm.precipitation_scale, chart_size.width(), chart_size.height(), dpr)
        if chart_key != state.chart_key:
            widgets.chart.setPixmap(render_chart(vm, chart_size, dpr))
            state = replace(state, chart_key=chart_key)
        holder[0] = state

    def show(view_model: DetailViewModel) -> None:
        if view_model != holder[0].view_model:
            holder[0] = replace(holder[0], view_model=view_model, dirty=True)

    def set_animated(animated: bool) -> None:
        holder[0] = replace(holder[0], animated=animated, banner_size=None)

    timer.timeout.connect(tick)
    timer.start(HIDDEN_MS)
    return DetailAnimator(show, set_animated, lambda: holder[0], tick)
