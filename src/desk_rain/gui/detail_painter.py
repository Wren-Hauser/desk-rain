"""Draws the detail window's painted parts: the animated sky banner and the hourly chart.

Both are plain functions of (view model, size[, time]) returning a pixmap, like
``render_card``. The animation loop decides when to call them.
"""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPixmap

from desk_rain.gui.detail_view_model import DetailViewModel
from desk_rain.gui.paint_kit import WHITE, draw_text, make_font, make_pen, rgba
from desk_rain.gui.sky_painter import paint_sky

BANNER_PADDING = 28.0
LABEL_EVERY = 3  # hours between labels on the chart

_ERROR = (255, 196, 120)
_RAIN_BLUE = (120, 180, 255)


def _blank(size: QSize, dpr: float) -> QPixmap:
    pixmap = QPixmap(size * dpr)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    return pixmap


def _painter(pixmap: QPixmap) -> QPainter:
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    return painter


# --- Banner -------------------------------------------------------------------------------------


def render_banner(vm: DetailViewModel, t: float, size: QSize, dpr: float) -> QPixmap:
    """The selected day's sky, with the headline weather over its left side."""
    pixmap = _blank(size, dpr)
    rect = QRectF(0, 0, size.width(), size.height())
    painter = _painter(pixmap)
    paint_sky(painter, rect, vm.scene, t)

    # Darken behind the text (left) and towards the content below (bottom).
    side = QLinearGradient(rect.topLeft(), rect.topRight())
    side.setColorAt(0, rgba((0, 0, 0), 0.35))
    side.setColorAt(0.6, rgba((0, 0, 0), 0.0))
    painter.fillRect(rect, side)
    bottom = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    bottom.setColorAt(0.55, rgba((0, 0, 0), 0.0))
    bottom.setColorAt(1, rgba((0, 0, 0), 0.3))
    painter.fillRect(rect, bottom)

    left, width = BANNER_PADDING, rect.width() - 2 * BANNER_PADDING
    draw_text(
        painter,
        QRectF(left, 20, width, 22),
        vm.location,
        make_font(16, QFont.Weight.DemiBold),
        0.95,
    )
    draw_text(painter, QRectF(left, 42, width, 18), vm.when, make_font(13), 0.75)

    temperature_font = make_font(84, QFont.Weight.Light)
    temperature_width = QFontMetricsF(temperature_font).horizontalAdvance(vm.temperature)
    draw_text(
        painter,
        QRectF(left - 4, 62, temperature_width + 8, 104),
        vm.temperature,
        temperature_font,
        1.0,
    )
    beside = left + temperature_width + 22
    draw_text(
        painter,
        QRectF(beside, 86, rect.width() - beside - BANNER_PADDING, 30),
        vm.condition,
        make_font(24),
        0.98,
    )
    draw_text(
        painter,
        QRectF(beside, 118, rect.width() - beside - BANNER_PADDING, 20),
        vm.summary,
        make_font(14),
        0.85,
    )

    if vm.status:
        colour = _ERROR if vm.status_is_error else WHITE
        draw_text(
            painter,
            QRectF(left, rect.height() - 34, width, 18),
            vm.status,
            make_font(12),
            0.95,
            colour=colour,
        )
    if vm.busy:  # the card's pulsing "updating" dot, top right
        pulse = 0.5 + 0.5 * math.sin(t * 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba(WHITE, 0.35 + 0.5 * pulse))
        painter.drawEllipse(QPointF(rect.right() - BANNER_PADDING, 30), 3 + pulse, 3 + pulse)
    painter.end()
    return pixmap


# --- Hourly chart -------------------------------------------------------------------------------


def chart_layout(width: float, height: float) -> tuple[QRectF, QRectF]:
    """(temperature area, precipitation area). The temperature curve sits over the rain bars,
    with room above for its labels and below for the hour labels."""
    plot = QRectF(8, 26, width - 16, height - 26 - 40)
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
    """The selected day hour by hour: a temperature curve over precipitation bars (taller for
    more rain, more opaque when more likely), labelled every few hours."""
    pixmap = _blank(size, dpr)
    hours = vm.hours
    if not hours:
        return pixmap
    painter = _painter(pixmap)
    curve_area, bar_area = chart_layout(size.width(), size.height())
    step = curve_area.width() / len(hours)
    centres = [curve_area.left() + (index + 0.5) * step for index in range(len(hours))]

    # Precipitation bars, then a baseline.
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

    # Temperature curve with a soft fill beneath it.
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
    under.setColorAt(0, rgba(WHITE, 0.16))
    under.setColorAt(1, rgba(WHITE, 0.0))
    painter.fillPath(fill, under)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(make_pen(rgba(WHITE, 0.9), 2.2, round_cap=True))
    painter.drawPath(curve)

    # The current hour, on today's chart: a faint line, and "Now" in place of its hour label.
    now_index = next((index for index, hour in enumerate(hours) if hour.is_now), None)
    if now_index is not None:
        x = centres[now_index]
        painter.setPen(make_pen(rgba(WHITE, 0.35), 1))
        painter.drawLine(QPointF(x, 4), QPointF(x, bar_area.bottom()))

    centre = Qt.AlignmentFlag.AlignCenter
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
            align=centre,
        )
        draw_text(
            painter,
            QRectF(point.x() - 30, bar_area.bottom() + 6, 60, 15),
            "Now" if is_now else hour.label,
            make_font(12, QFont.Weight.DemiBold if is_now else QFont.Weight.Normal),
            1.0 if is_now else 0.7,
            align=centre,
        )
        if hour.precipitation_probability:
            draw_text(
                painter,
                QRectF(point.x() - 30, bar_area.bottom() + 21, 60, 14),
                f"{hour.precipitation_probability}%",
                make_font(11),
                0.9,
                colour=_RAIN_BLUE,
                align=centre,
            )
    painter.end()
    return pixmap
