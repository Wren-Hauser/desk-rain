"""Paints the detail window: a whole-window animated sky with glass panels over it.

Two layers, so animating stays cheap:
- ``render_foreground``: the panels, text, icons and chart. Drawn once per view model and
  window size, then cached by the animation loop.
- ``render_frame``: each frame. The sky for time ``t`` (shaded deeper towards the bottom, for
  legibility) under the cached foreground, plus the bits that move (the cloud panel, hover
  highlight, busy dot, day cross-fades).

Both are plain functions, like ``render_card``; geometry comes from ``detail_layout``.
"""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPixmap

from desk_rain.gui.cloud_painter import CloudFrame, paint_cloud_panel
from desk_rain.gui.detail_layout import Box, DetailLayout
from desk_rain.gui.detail_view_model import DayTab, DetailViewModel, Tile
from desk_rain.gui.paint_kit import WHITE, draw_text, icon_pixmap, make_font, make_pen, rgba
from desk_rain.gui.scene import SceneSpec
from desk_rain.gui.sky_painter import paint_sky

ATTRIBUTION = (
    "Weather data by Open-Meteo.com (CC BY 4.0) · Air quality: Copernicus Atmosphere Monitoring"
    " Service, via Open-Meteo · Icons: Meteocons by Bas Milius"
)
LABEL_EVERY = 3  # hours between labels on the chart
PANEL_RADIUS = 16.0
DAY_ICON_SIZE = 40

_ERROR = (255, 196, 120)
_RAIN_BLUE = (120, 180, 255)
_GLASS = (10, 16, 28)
_CENTRE = Qt.AlignmentFlag.AlignCenter
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_TOP_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop


def _blank(size: QSize, dpr: float) -> QPixmap:
    pixmap = QPixmap(size * dpr)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    return pixmap


def _painter(pixmap: QPixmap) -> QPainter:
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    return painter


def _rect(box: Box) -> QRectF:
    return QRectF(*box)


def _glass(painter: QPainter, box: Box, *, selected: bool = False) -> None:
    """A frosted panel: dark enough for white text on a bright sky, light enough to see the
    weather through. The selected day is lit up, over the same dark glass, so its text stays
    legible on bright clouds."""
    rect = _rect(box).adjusted(0.5, 0.5, -0.5, -0.5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(rgba(_GLASS, 0.34))
    painter.drawRoundedRect(rect, PANEL_RADIUS, PANEL_RADIUS)
    if selected:
        painter.setBrush(rgba(WHITE, 0.12))
        painter.drawRoundedRect(rect, PANEL_RADIUS, PANEL_RADIUS)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(make_pen(rgba(WHITE, 0.6 if selected else 0.13), 1.5 if selected else 1))
    painter.drawRoundedRect(rect, PANEL_RADIUS, PANEL_RADIUS)


# --- Frames -------------------------------------------------------------------------------------


def render_frame(
    scene: SceneSpec,
    t: float,
    foreground: QPixmap,
    size: QSize,
    dpr: float,
    *,
    previous: tuple[SceneSpec, QPixmap] | None = None,
    progress: float = 1.0,
    hover: Box | None = None,
    busy_dot: tuple[float, float] | None = None,
    clouds: CloudFrame | None = None,
) -> QPixmap:
    """One frame. ``previous`` (scene, foreground) cross-fades into the current ones as
    ``progress`` runs from 0 to 1, e.g. after picking another day."""
    pixmap = QPixmap(size * dpr)  # no clearing needed: the opaque sky covers every pixel
    pixmap.setDevicePixelRatio(dpr)
    rect = QRectF(0, 0, size.width(), size.height())
    painter = _painter(pixmap)
    fading = previous is not None and progress < 1
    if fading:
        paint_sky(painter, rect, previous[0], t, shaded=True)
        painter.setOpacity(progress)
    paint_sky(painter, rect, scene, t, shaded=True)
    painter.setOpacity(1)

    if fading:
        painter.setOpacity(1 - progress)
        painter.drawPixmap(QPointF(0, 0), previous[1])
        painter.setOpacity(progress)
    painter.drawPixmap(QPointF(0, 0), foreground)
    if clouds is not None:
        paint_cloud_panel(painter, clouds, t, PANEL_RADIUS)
    painter.setOpacity(1)

    if hover is not None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba(WHITE, 0.08))
        painter.drawRoundedRect(_rect(hover), PANEL_RADIUS, PANEL_RADIUS)
    if busy_dot is not None:  # the card's pulsing "updating" dot
        pulse = 0.5 + 0.5 * math.sin(t * 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba(WHITE, 0.35 + 0.5 * pulse))
        painter.drawEllipse(QPointF(*busy_dot), 3 + pulse, 3 + pulse)
    painter.end()
    return pixmap


def busy_dot_position(layout: DetailLayout) -> tuple[float, float]:
    """Just right of the "updated" line, by the window controls."""
    x, y, width, height = layout.header
    return x + width + 6, y + height / 2


# --- Foreground ---------------------------------------------------------------------------------


def render_foreground(
    vm: DetailViewModel, layout: DetailLayout, size: QSize, dpr: float
) -> QPixmap:
    pixmap = _blank(size, dpr)
    painter = _painter(pixmap)
    _paint_header(painter, layout, vm)
    _paint_hero(painter, layout.hero, vm)
    for index, (box, tab) in enumerate(zip(layout.days, vm.days, strict=False)):
        _paint_day(painter, box, tab, selected=index == vm.selected_day)
    if vm.days:
        _paint_chart_panel(painter, layout.chart_panel, vm)
        if not vm.clouds.hours:  # otherwise it's drawn every frame: see cloud_painter
            _glass(painter, layout.clouds.panel)
    for box, tile in zip(layout.tiles, vm.tiles, strict=False):
        _paint_tile(painter, box, tile)
    draw_text(painter, _rect(layout.footer), ATTRIBUTION, make_font(11), 0.55)
    painter.end()
    return pixmap


def _paint_header(painter: QPainter, layout: DetailLayout, vm: DetailViewModel) -> None:
    # The place picker is a real widget over the left of the header; this is the right side.
    x, y, width, height = layout.header
    picker_right = layout.picker[0] + layout.picker[2] + 16
    box = QRectF(picker_right, y, x + width - picker_right - 16, height)
    if vm.status:
        colour = _ERROR if vm.status_is_error else WHITE
        draw_text(painter, box, vm.status, make_font(13), 0.95, colour=colour, align=_RIGHT)
    else:
        draw_text(painter, box, vm.updated, make_font(13), 0.75, align=_RIGHT)


def _paint_hero(painter: QPainter, box: Box, vm: DetailViewModel) -> None:
    x, y, width, _ = box
    draw_text(painter, QRectF(x, y, width, 22), vm.when, make_font(15, QFont.Weight.DemiBold), 0.9)
    temperature_font = make_font(88, QFont.Weight.Light)
    temperature_width = QFontMetricsF(temperature_font).horizontalAdvance(vm.temperature)
    draw_text(
        painter,
        QRectF(x - 4, y + 18, temperature_width + 8, 100),
        vm.temperature,
        temperature_font,
        1.0,
    )
    beside = x + temperature_width + 24
    rest = x + width - beside
    draw_text(painter, QRectF(beside, y + 42, rest, 34), vm.condition, make_font(28), 0.98)
    draw_text(painter, QRectF(beside, y + 78, rest, 22), vm.summary, make_font(15), 0.85)


def _paint_day(painter: QPainter, box: Box, tab: DayTab, *, selected: bool) -> None:
    _glass(painter, box, selected=selected)
    x, y, width, _ = box
    draw_text(
        painter,
        QRectF(x, y + 8, width, 18),
        tab.label,
        make_font(14, QFont.Weight.DemiBold),
        0.95,
        align=_CENTRE,
    )
    icon = icon_pixmap(tab.icon_name, DAY_ICON_SIZE, painter.device().devicePixelRatioF())
    painter.drawPixmap(QPointF(x + width / 2 - DAY_ICON_SIZE / 2, y + 28), icon)
    high_font, low_font = make_font(14, QFont.Weight.DemiBold), make_font(14)
    high_width = QFontMetricsF(high_font).horizontalAdvance(tab.high + "  ")
    low_width = QFontMetricsF(low_font).horizontalAdvance(tab.low)
    left = x + width / 2 - (high_width + low_width) / 2
    draw_text(painter, QRectF(left, y + 68, high_width, 18), tab.high, high_font, 1.0)
    draw_text(painter, QRectF(left + high_width, y + 68, low_width + 2, 18), tab.low, low_font, 0.6)
    draw_text(
        painter,
        QRectF(x, y + 85, width, 15),
        tab.precipitation,
        make_font(12),
        0.95,
        colour=_RAIN_BLUE,
        align=_CENTRE,
    )


def _paint_chart_panel(painter: QPainter, box: Box, vm: DetailViewModel) -> None:
    _glass(painter, box)
    x, y, width, height = box
    title_row = QRectF(x + 18, y + 10, width - 36, 22)
    draw_text(painter, title_row, "Hour by hour", make_font(15, QFont.Weight.DemiBold), 0.95)
    draw_text(painter, title_row, vm.chart_caption, make_font(13), 0.7, align=_RIGHT)
    paint_chart(painter, QRectF(x + 12, y + 36, width - 24, height - 44), vm)


def _paint_tile(painter: QPainter, box: Box, tile: Tile) -> None:
    _glass(painter, box)
    x, y, width, height = box
    inner_x, inner_width = x + 16, width - 32
    draw_text(
        painter,
        QRectF(inner_x, y + 12, inner_width, 16),
        tile.title.upper(),
        make_font(11, QFont.Weight.DemiBold),
        0.6,
    )
    draw_text(
        painter,
        QRectF(inner_x, y + 28, inner_width, 34),
        tile.value,
        make_font(27, QFont.Weight.Light),
        1.0,
    )
    caption_top = y + 64
    if tile.meter is not None:
        track = QRectF(inner_x, y + 64, inner_width, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba(WHITE, 0.15))
        painter.drawRoundedRect(track, 2, 2)
        filled = QRectF(track.x(), track.y(), max(4.0, track.width() * tile.meter), track.height())
        painter.setBrush(rgba(tile.meter_colour, 0.95))
        painter.drawRoundedRect(filled, 2, 2)
        caption_top = y + 74
    draw_text(
        painter,
        QRectF(inner_x, caption_top, inner_width, y + height - caption_top - 8),
        tile.caption,
        make_font(12),
        0.78,
        align=_TOP_LEFT,
        wrap=True,
    )


# --- Hourly chart -------------------------------------------------------------------------------


def chart_layout(width: float, height: float) -> tuple[QRectF, QRectF]:
    """(temperature area, precipitation area), relative to the chart's own box. The curve sits
    over the rain bars, with room above for its labels and below for the hour labels."""
    plot = QRectF(8, 22, width - 16, height - 22 - 38)
    curve = QRectF(plot.left(), plot.top(), plot.width(), plot.height() * 0.58)
    bars = QRectF(
        plot.left(), plot.top() + plot.height() * 0.55, plot.width(), plot.height() * 0.45
    )
    return curve, bars


def labelled_hours(count: int, now_index: int | None) -> list[int]:
    """Pure: which hours get labels: every few hours, plus the current one. Regular labels
    right next to "Now" are dropped, so labels never overlap."""
    regular = list(range(0, count, LABEL_EVERY))
    if now_index is None:
        return regular
    return sorted({now_index, *(index for index in regular if abs(index - now_index) > 1)})


def render_chart(vm: DetailViewModel, size: QSize, dpr: float) -> QPixmap:
    """The chart alone, on a transparent pixmap."""
    pixmap = _blank(size, dpr)
    painter = _painter(pixmap)
    paint_chart(painter, QRectF(0, 0, size.width(), size.height()), vm)
    painter.end()
    return pixmap


def paint_chart(painter: QPainter, box: QRectF, vm: DetailViewModel) -> None:
    """The selected day hour by hour: a temperature curve over precipitation bars (taller for
    more rain, more opaque when more likely), labelled every few hours."""
    hours = vm.hours
    if not hours:
        return
    painter.save()
    painter.translate(box.topLeft())
    curve_area, bar_area = chart_layout(box.width(), box.height())
    step = curve_area.width() / len(hours)
    centres = [curve_area.left() + (index + 0.5) * step for index in range(len(hours))]

    painter.setPen(Qt.PenStyle.NoPen)
    for x, hour in zip(centres, hours, strict=True):
        share = min(1.0, hour.precipitation / vm.precipitation_scale)
        if share <= 0:
            continue
        chance = (hour.precipitation_probability or 50) / 100
        bar_height = max(2.0, share * bar_area.height())
        bar = QRectF(x - step * 0.28, bar_area.bottom() - bar_height, step * 0.56, bar_height)
        painter.setBrush(rgba(_RAIN_BLUE, 0.3 + 0.6 * chance))
        painter.drawRoundedRect(bar, 2, 2)
    painter.setPen(make_pen(rgba(WHITE, 0.15), 1))
    painter.drawLine(
        QPointF(bar_area.left(), bar_area.bottom()), QPointF(bar_area.right(), bar_area.bottom())
    )

    low = min(hour.temperature for hour in hours)
    span = max(1.0, max(hour.temperature for hour in hours) - low)
    points = [
        QPointF(x, curve_area.bottom() - (hour.temperature - low) / span * curve_area.height())
        for x, hour in zip(centres, hours, strict=True)
    ]
    curve = QPainterPath(points[0])
    for previous, point in zip(points, points[1:], strict=False):
        middle_x = (previous.x() + point.x()) / 2
        curve.cubicTo(QPointF(middle_x, previous.y()), QPointF(middle_x, point.y()), point)
    fill = QPainterPath(curve)
    fill.lineTo(points[-1].x(), bar_area.bottom())
    fill.lineTo(points[0].x(), bar_area.bottom())
    fill.closeSubpath()
    under = QLinearGradient(curve_area.topLeft(), QPointF(curve_area.left(), bar_area.bottom()))
    under.setColorAt(0, rgba(WHITE, 0.18))
    under.setColorAt(1, rgba(WHITE, 0.0))
    painter.fillPath(fill, under)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(make_pen(rgba(WHITE, 0.92), 2.2, round_cap=True))
    painter.drawPath(curve)

    # The current hour, on today's chart: a faint line, and "Now" in place of its hour label.
    now_index = next((index for index, hour in enumerate(hours) if hour.is_now), None)
    if now_index is not None:
        x = centres[now_index]
        painter.setPen(make_pen(rgba(WHITE, 0.35), 1))
        painter.drawLine(QPointF(x, 4), QPointF(x, bar_area.bottom()))

    for index in labelled_hours(len(hours), now_index):
        point, hour, is_now = points[index], hours[index], index == now_index
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba(WHITE, 1))
        painter.drawEllipse(point, 3, 3)
        draw_text(
            painter,
            QRectF(point.x() - 30, point.y() - 22, 60, 16),
            hour.temperature_text,
            make_font(13, QFont.Weight.DemiBold),
            1,
            align=_CENTRE,
        )
        draw_text(
            painter,
            QRectF(point.x() - 30, bar_area.bottom() + 6, 60, 15),
            "Now" if is_now else hour.label,
            make_font(12, QFont.Weight.DemiBold if is_now else QFont.Weight.Normal),
            1.0 if is_now else 0.7,
            align=_CENTRE,
        )
        if hour.precipitation_probability:
            draw_text(
                painter,
                QRectF(point.x() - 30, bar_area.bottom() + 21, 60, 14),
                f"{hour.precipitation_probability}%",
                make_font(11),
                0.9,
                colour=_RAIN_BLUE,
                align=_CENTRE,
            )
    painter.restore()
