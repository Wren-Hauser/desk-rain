"""Draws one frame of the weather card: the animated sky, then the text over it.

``render_card`` is a plain function of (view model, time, hover amount): it keeps no state, so
the animation loop just calls it on every tick. Geometry comes from the pure ``scene`` module;
this module only turns it into paint.
"""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from desk_rain.gui.paint_kit import WHITE, draw_text, icon_pixmap, make_font, make_pen, rgba
from desk_rain.gui.sky_painter import paint_sky
from desk_rain.gui.view_model import ViewModel

CARD_SIZE = QSize(320, 220)
CORNER_RADIUS = 18.0
PADDING = 18.0
ATTRIBUTION = "Weather: Open-Meteo.com · Icons: Meteocons"

_ERROR = (255, 196, 120)  # amber reads as "attention" on every sky colour
_RAIN_BLUE = (150, 200, 255)


def render_card(view_model: ViewModel, t: float, hover: float, size: QSize, dpr: float) -> QPixmap:
    """One frame. ``t`` is seconds since the animation started; ``hover`` runs 0 (at rest)
    to 1 (details shown) and cross-fades between the two layouts."""
    pixmap = QPixmap(size * dpr)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    rect = QRectF(0, 0, size.width(), size.height())

    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    outline = QPainterPath()
    outline.addRoundedRect(rect, CORNER_RADIUS, CORNER_RADIUS)
    painter.setClipPath(outline)

    paint_sky(painter, rect, view_model.scene, t)
    # A soft shade behind the text keeps it legible on bright skies; deeper for the details.
    shade = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    shade.setColorAt(0, rgba((0, 0, 0), 0.25 * hover))
    shade.setColorAt(1, rgba((0, 0, 0), 0.30 + 0.25 * hover))
    painter.fillRect(rect, shade)

    if hover < 1:
        _paint_at_rest(painter, rect, view_model, opacity=1 - hover, lift=-10 * hover)
    if hover > 0:
        _paint_details(painter, rect, view_model, opacity=hover, lift=8 * (1 - hover))
    _paint_status_dot(painter, rect, view_model, t)

    painter.setClipping(False)
    painter.setBrush(Qt.BrushStyle.NoBrush)  # outline only: earlier steps leave brushes set
    painter.setPen(QPen(rgba(WHITE, 0.18), 1))
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), CORNER_RADIUS, CORNER_RADIUS)
    painter.end()
    return pixmap


# --- Layout -------------------------------------------------------------------------------------

DAY_ROW_TOP, DAY_ROW_HEIGHT = 134.0, 64.0  # the day columns in the details view


def day_column_rect(index: int, day_count: int, card_width: float) -> QRectF:
    column = (card_width - 2 * PADDING) / day_count
    return QRectF(PADDING + index * column, DAY_ROW_TOP, column, DAY_ROW_HEIGHT)


def day_column_at(x: float, y: float, day_count: int, card_width: float) -> int | None:
    """Pure: which day column of the details view is at (x, y), if any. Lets a click on the
    card open that day in the detail window."""
    for index in range(day_count):
        if day_column_rect(index, day_count, card_width).contains(QPointF(x, y)):
            return index
    return None


# --- Text ---------------------------------------------------------------------------------------


def _paint_at_rest(
    painter: QPainter, rect: QRectF, vm: ViewModel, *, opacity: float, lift: float
) -> None:
    painter.setOpacity(opacity)
    painter.translate(0, lift)
    width, height = rect.width(), rect.height()
    draw_text(
        painter,
        QRectF(PADDING, 14, width - 2 * PADDING - 16, 20),
        vm.location,
        make_font(13, QFont.Weight.DemiBold),
        0.92,
    )
    draw_text(
        painter,
        QRectF(PADDING - 4, 34, width, 80),
        vm.temperature,
        make_font(68, QFont.Weight.Light),
        1.0,
    )
    draw_text(
        painter, QRectF(PADDING, 116, width - 2 * PADDING, 24), vm.condition, make_font(17), 0.98
    )
    extra = "   ·   ".join(part for part in (vm.high_low, vm.feels_like) if part)
    draw_text(painter, QRectF(PADDING, 142, width - 2 * PADDING, 18), extra, make_font(12), 0.85)

    footer = QRectF(PADDING, height - 30, width - 2 * PADDING, 18)
    if vm.status:
        colour = _ERROR if vm.status_is_error else WHITE
        draw_text(painter, footer, vm.status, make_font(11), 0.95, colour=colour)
    else:
        draw_text(painter, footer, vm.updated, make_font(11), 0.6)
    painter.translate(0, -lift)
    painter.setOpacity(1)


def _paint_details(
    painter: QPainter, rect: QRectF, vm: ViewModel, *, opacity: float, lift: float
) -> None:
    painter.setOpacity(opacity)
    painter.translate(0, lift)
    width, height = rect.width(), rect.height()
    inner = width - 2 * PADDING

    headline = f"{vm.temperature}  {vm.condition}".strip()
    draw_text(
        painter,
        QRectF(PADDING, 12, inner - 16, 18),
        vm.location,
        make_font(12, QFont.Weight.DemiBold),
        0.95,
    )
    draw_text(
        painter,
        QRectF(PADDING, 30, inner, 16),
        f"{headline}  ·  {vm.details}" if vm.details else headline,
        make_font(11),
        0.8,
    )

    if vm.hourly:
        _paint_hourly(painter, QRectF(PADDING + 4, 66, inner - 8, 40), vm)
    for index, day in enumerate(vm.daily):
        _paint_day(painter, day_column_rect(index, len(vm.daily), width), day)
    draw_text(
        painter,
        QRectF(PADDING, height - 18, inner, 14),
        ATTRIBUTION,
        make_font(9),
        0.5,
        align=Qt.AlignmentFlag.AlignCenter,
    )
    painter.translate(0, -lift)
    painter.setOpacity(1)


def _paint_hourly(painter: QPainter, area: QRectF, vm: ViewModel) -> None:
    """A smooth temperature curve with rain-chance bars, labelled every third hour."""
    hours = vm.hourly
    low = min(hour.temperature for hour in hours)
    span = max(1.0, max(hour.temperature for hour in hours) - low)
    step = area.width() / max(1, len(hours) - 1)
    points = [
        QPointF(
            area.left() + index * step,
            area.bottom() - (hour.temperature - low) / span * area.height(),
        )
        for index, hour in enumerate(hours)
    ]

    painter.setPen(Qt.PenStyle.NoPen)
    for point, hour in zip(points, hours, strict=True):
        chance = (hour.precipitation_probability or 0) / 100
        if chance >= 0.1:
            bar = QRectF(point.x() - 3, area.bottom() + 8 - 22 * chance, 6, 22 * chance)
            painter.setBrush(rgba(_RAIN_BLUE, 0.25 + 0.5 * chance))
            painter.drawRoundedRect(bar, 2, 2)

    curve = QPainterPath(points[0])
    for previous, point in zip(points, points[1:], strict=False):
        middle_x = (previous.x() + point.x()) / 2
        curve.cubicTo(QPointF(middle_x, previous.y()), QPointF(middle_x, point.y()), point)
    fill = QPainterPath(curve)
    fill.lineTo(points[-1].x(), area.bottom() + 8)
    fill.lineTo(points[0].x(), area.bottom() + 8)
    fill.closeSubpath()
    under = QLinearGradient(area.topLeft(), area.bottomLeft())
    under.setColorAt(0, rgba(WHITE, 0.22))
    under.setColorAt(1, rgba(WHITE, 0.0))
    painter.fillPath(fill, under)
    painter.setPen(make_pen(rgba(WHITE, 0.9), 2, round_cap=True))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(curve)

    for index, (point, hour) in enumerate(zip(points, hours, strict=True)):
        if index % 3:
            continue
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba(WHITE, 1))
        painter.drawEllipse(point, 2.5, 2.5)
        label = QRectF(point.x() - 24, point.y() - 19, 48, 14)
        draw_text(
            painter,
            label,
            hour.temperature_text,
            make_font(11, QFont.Weight.DemiBold),
            1,
            align=Qt.AlignmentFlag.AlignCenter,
        )
        below = QRectF(point.x() - 24, area.bottom() + 10, 48, 14)
        draw_text(
            painter, below, hour.label, make_font(10), 0.7, align=Qt.AlignmentFlag.AlignCenter
        )


def _paint_day(painter: QPainter, column: QRectF, day) -> None:
    centre = Qt.AlignmentFlag.AlignCenter
    draw_text(
        painter,
        QRectF(column.left(), column.top(), column.width(), 14),
        day.label,
        make_font(11, QFont.Weight.DemiBold),
        0.9,
        align=centre,
    )
    icon = icon_pixmap(day.icon_name, 30, painter.device().devicePixelRatioF())
    painter.drawPixmap(QPointF(column.center().x() - 15, column.top() + 14), icon)
    temps = QRectF(column.left(), column.top() + 44, column.width(), 14)
    high_width = QFontMetricsF(make_font(11, QFont.Weight.DemiBold)).horizontalAdvance(
        day.high + " "
    )
    low_width = QFontMetricsF(make_font(11)).horizontalAdvance(day.low)
    left = column.center().x() - (high_width + low_width) / 2
    draw_text(
        painter,
        QRectF(left, temps.top(), high_width, 14),
        day.high,
        make_font(11, QFont.Weight.DemiBold),
        1,
    )
    draw_text(
        painter,
        QRectF(left + high_width, temps.top(), low_width + 2, 14),
        day.low,
        make_font(11),
        0.6,
    )


def _paint_status_dot(painter: QPainter, rect: QRectF, vm: ViewModel, t: float) -> None:
    """Top right: a softly pulsing dot while updating, an amber one after an error."""
    centre = QPointF(rect.right() - PADDING, 24)
    painter.setPen(Qt.PenStyle.NoPen)
    if vm.busy:
        pulse = 0.5 + 0.5 * math.sin(t * 5)
        painter.setBrush(rgba(WHITE, 0.35 + 0.5 * pulse))
        painter.drawEllipse(centre, 3 + pulse, 3 + pulse)
    elif vm.status_is_error:
        painter.setBrush(rgba(_ERROR, 0.95))
        painter.drawEllipse(centre, 3.5, 3.5)
