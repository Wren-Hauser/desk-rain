"""Draws one frame of the weather card: the animated sky, then the text over it.

``render_card`` is a plain function of (view model, time, hover amount): it keeps no state, so
the animation loop just calls it on every tick. Geometry comes from the pure ``scene`` module;
this module only turns it into paint.
"""

import math
from functools import lru_cache

from PySide6.QtCore import QByteArray, QLineF, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer

from desk_rain.gui import scene
from desk_rain.gui.icons import load_icon_svg
from desk_rain.gui.scene import DayPhase, Rgb, SceneSpec
from desk_rain.gui.view_model import ViewModel

CARD_SIZE = QSize(320, 220)
CORNER_RADIUS = 18.0
PADDING = 18.0
ATTRIBUTION = "Weather: Open-Meteo.com · Icons: Meteocons"

_WHITE = (255, 255, 255)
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
    shade.setColorAt(0, _rgba((0, 0, 0), 0.25 * hover))
    shade.setColorAt(1, _rgba((0, 0, 0), 0.30 + 0.25 * hover))
    painter.fillRect(rect, shade)

    if hover < 1:
        _paint_at_rest(painter, rect, view_model, opacity=1 - hover, lift=-10 * hover)
    if hover > 0:
        _paint_details(painter, rect, view_model, opacity=hover, lift=8 * (1 - hover))
    _paint_status_dot(painter, rect, view_model, t)

    painter.setClipping(False)
    painter.setBrush(Qt.BrushStyle.NoBrush)  # outline only: earlier steps leave brushes set
    painter.setPen(QPen(_rgba(_WHITE, 0.18), 1))
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), CORNER_RADIUS, CORNER_RADIUS)
    painter.end()
    return pixmap


# --- Sky ----------------------------------------------------------------------------------------


def paint_sky(painter: QPainter, rect: QRectF, spec: SceneSpec, t: float) -> None:
    width, height = rect.width(), rect.height()
    top, bottom = scene.sky_gradient(spec)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    gradient.setColorAt(0, QColor(*top))
    gradient.setColorAt(1, QColor(*bottom))
    painter.fillRect(rect, gradient)

    painter.setPen(Qt.PenStyle.NoPen)
    for star in scene.stars(spec, t, width, height):
        painter.setBrush(_rgba(_WHITE, star.alpha))
        painter.drawEllipse(QPointF(star.x, star.y), star.radius, star.radius)

    _paint_sun_or_moon(painter, spec, t, width, height)
    for cloud in scene.clouds(spec, t, width, height):
        _paint_cloud(painter, cloud, scene.cloud_colour(spec))
    for band in scene.fog_bands(spec, t, width, height):
        _soft_ellipse(
            painter,
            QPointF(width / 2 + band.x_offset, band.y),
            width * 0.9,
            26,
            (225, 230, 235),
            band.alpha,
        )

    _paint_streaks(painter, scene.streaks(spec, t, width, height))
    _paint_flakes(painter, scene.flakes(spec, t, width, height))
    _paint_gusts(painter, scene.gusts(spec, t, width, height))

    flash, strike = scene.lightning(spec, t)
    if flash > 0.02:
        painter.fillRect(rect, _rgba((235, 240, 255), 0.45 * flash))
        if flash > 0.3:
            bolt = QPolygonF([QPointF(x, y) for x, y in scene.bolt(strike, width, height)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_rgba((200, 215, 255), 0.35 * flash), 6))
            painter.drawPolyline(bolt)
            painter.setPen(QPen(_rgba(_WHITE, flash), 1.8))
            painter.drawPolyline(bolt)


def _paint_sun_or_moon(
    painter: QPainter, spec: SceneSpec, t: float, width: float, height: float
) -> None:
    visibility = scene.sun_visibility(spec)
    if visibility <= 0:
        return
    x, y = scene.sun_position(spec, width, height)
    centre = QPointF(x, y)
    if spec.phase is DayPhase.NIGHT:
        _soft_ellipse(painter, centre, 70, 70, (200, 215, 255), 0.25 * visibility)
        moon = QPainterPath()
        moon.addEllipse(centre, 15, 15)
        bite = QPainterPath()
        bite.addEllipse(centre + QPointF(7, -5), 13, 13)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_rgba((236, 240, 250), 0.95 * visibility))
        painter.drawPath(moon.subtracted(bite))
        return

    golden = spec.phase is DayPhase.GOLDEN
    core: Rgb = (255, 180, 100) if golden else (255, 222, 120)
    # Breathing glow and slowly turning rays: alive, but calm.
    breathe = 1 + 0.06 * math.sin(t * 0.8)
    _soft_ellipse(painter, centre, 110 * breathe, 110 * breathe, core, 0.45 * visibility)
    painter.setPen(_pen(_rgba(core, 0.22 * visibility), 2, round_cap=True))
    for ray in range(12):
        angle = math.radians(ray * 30 + t * 4)
        inner, outer = 30, 44 + 5 * math.sin(t * 1.3 + ray)
        painter.drawLine(
            QLineF(
                x + inner * math.cos(angle),
                y + inner * math.sin(angle),
                x + outer * math.cos(angle),
                y + outer * math.sin(angle),
            )
        )
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_rgba((255, 236, 170) if golden else (255, 246, 205), visibility))
    painter.drawEllipse(centre, 20, 20)


# Puffs per cloud as (dx, dy, radius) relative to its scale: a flat base with a domed top.
_PUFFS = (
    (-0.55, 0.1, 0.45),
    (-0.15, -0.15, 0.6),
    (0.3, -0.05, 0.5),
    (0.65, 0.15, 0.38),
    (0.05, 0.2, 0.55),
)


def _paint_cloud(painter: QPainter, cloud: scene.Cloud, colour: Rgb) -> None:
    # A cloud's shape never changes, only its position: draw it once, then reuse the sprite.
    dpr = painter.device().devicePixelRatioF()
    sprite = _cloud_sprite(
        colour, round(cloud.scale), round(cloud.phase, 2), round(cloud.alpha, 2), dpr
    )
    half_width, half_height = sprite.width() / dpr / 2, sprite.height() / dpr / 2
    painter.drawPixmap(QPointF(cloud.x - half_width, cloud.y - half_height), sprite)


@lru_cache(maxsize=32)
def _cloud_sprite(colour: Rgb, scale: int, phase: float, alpha: float, dpr: float) -> QPixmap:
    """Overlapping soft puffs on a transparent pixmap, centred on the cloud's middle."""
    half_width, half_height = 1.6 * scale, 0.8 * scale  # bounds every puff, wobble included
    pixmap = QPixmap(QSize(round(2 * half_width * dpr), round(2 * half_height * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for index, (dx, dy, radius) in enumerate(_PUFFS):
        # Vary each cloud's shape a little using its phase.
        wobble = 1 + 0.15 * math.sin(phase + index * 1.9)
        centre = QPointF(half_width + dx * scale, half_height + dy * scale * 0.6)
        size = radius * scale * wobble
        _soft_ellipse(painter, centre, size * 1.25, size * 0.8, colour, alpha)
    painter.end()
    return pixmap


def _paint_streaks(painter: QPainter, streaks: list[scene.Streak]) -> None:
    # Bucket by brightness: one drawLines call per bucket instead of one call per drop.
    buckets: dict[int, list[QLineF]] = {}
    for streak in streaks:
        buckets.setdefault(round(streak.alpha * 5), []).append(
            QLineF(streak.x1, streak.y1, streak.x2, streak.y2)
        )
    for level, lines in buckets.items():
        # Flat caps: round ones look the same at this size but are ~4x slower to rasterise.
        painter.setPen(_pen(_rgba((215, 228, 245), level / 5), 1.2))
        painter.drawLines(lines)


def _paint_flakes(painter: QPainter, flakes: list[scene.Flake]) -> None:
    buckets: dict[tuple[int, int], list[QPointF]] = {}
    for flake in flakes:
        key = (round(flake.radius * 2), round(flake.alpha * 4))
        buckets.setdefault(key, []).append(QPointF(flake.x, flake.y))
    for (diameter, level), points in buckets.items():
        painter.setPen(_pen(_rgba(_WHITE, level / 4), max(1, diameter), round_cap=True))
        painter.drawPoints(QPolygonF(points))


def _paint_gusts(painter: QPainter, gusts: list[scene.Gust]) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for gust in gusts:
        path = QPainterPath(QPointF(gust.x, gust.y))
        path.quadTo(
            QPointF(gust.x + gust.length / 2, gust.y + gust.bend),
            QPointF(gust.x + gust.length, gust.y),
        )
        painter.setPen(_pen(_rgba(_WHITE, gust.alpha), 1.3))
        painter.drawPath(path)


def _soft_ellipse(
    painter: QPainter, centre: QPointF, rx: float, ry: float, colour: Rgb, alpha: float
) -> None:
    """An ellipse that fades out towards its edge: clouds, glow and fog are built from these."""
    gradient = QRadialGradient(centre, max(rx, ry))
    gradient.setColorAt(0, _rgba(colour, alpha))
    gradient.setColorAt(0.55, _rgba(colour, alpha * 0.6))
    gradient.setColorAt(1, _rgba(colour, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(centre, rx, ry)


# --- Text ---------------------------------------------------------------------------------------


def _paint_at_rest(
    painter: QPainter, rect: QRectF, vm: ViewModel, *, opacity: float, lift: float
) -> None:
    painter.setOpacity(opacity)
    painter.translate(0, lift)
    width, height = rect.width(), rect.height()
    _text(
        painter,
        QRectF(PADDING, 14, width - 2 * PADDING - 16, 20),
        vm.location,
        _font(13, QFont.Weight.DemiBold),
        0.92,
    )
    _text(
        painter,
        QRectF(PADDING - 4, 34, width, 80),
        vm.temperature,
        _font(68, QFont.Weight.Light),
        1.0,
    )
    _text(painter, QRectF(PADDING, 116, width - 2 * PADDING, 24), vm.condition, _font(17), 0.98)
    extra = "   ·   ".join(part for part in (vm.high_low, vm.feels_like) if part)
    _text(painter, QRectF(PADDING, 142, width - 2 * PADDING, 18), extra, _font(12), 0.85)

    footer = QRectF(PADDING, height - 30, width - 2 * PADDING, 18)
    if vm.status:
        colour = _ERROR if vm.status_is_error else _WHITE
        _text(painter, footer, vm.status, _font(11), 0.95, colour=colour)
    else:
        _text(painter, footer, vm.updated, _font(11), 0.6)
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
    _text(
        painter,
        QRectF(PADDING, 12, inner - 16, 18),
        vm.location,
        _font(12, QFont.Weight.DemiBold),
        0.95,
    )
    _text(
        painter,
        QRectF(PADDING, 30, inner, 16),
        f"{headline}  ·  {vm.details}" if vm.details else headline,
        _font(11),
        0.8,
    )

    if vm.hourly:
        _paint_hourly(painter, QRectF(PADDING + 4, 66, inner - 8, 40), vm)
    for index, day in enumerate(vm.daily):
        column = inner / len(vm.daily)
        _paint_day(painter, QRectF(PADDING + index * column, 134, column, 64), day)
    _text(
        painter,
        QRectF(PADDING, height - 18, inner, 14),
        ATTRIBUTION,
        _font(9),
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
            painter.setBrush(_rgba(_RAIN_BLUE, 0.25 + 0.5 * chance))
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
    under.setColorAt(0, _rgba(_WHITE, 0.22))
    under.setColorAt(1, _rgba(_WHITE, 0.0))
    painter.fillPath(fill, under)
    painter.setPen(_pen(_rgba(_WHITE, 0.9), 2, round_cap=True))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(curve)

    for index, (point, hour) in enumerate(zip(points, hours, strict=True)):
        if index % 3:
            continue
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_rgba(_WHITE, 1))
        painter.drawEllipse(point, 2.5, 2.5)
        label = QRectF(point.x() - 24, point.y() - 19, 48, 14)
        _text(
            painter,
            label,
            hour.temperature_text,
            _font(11, QFont.Weight.DemiBold),
            1,
            align=Qt.AlignmentFlag.AlignCenter,
        )
        below = QRectF(point.x() - 24, area.bottom() + 10, 48, 14)
        _text(painter, below, hour.label, _font(10), 0.7, align=Qt.AlignmentFlag.AlignCenter)


def _paint_day(painter: QPainter, column: QRectF, day) -> None:
    centre = Qt.AlignmentFlag.AlignCenter
    _text(
        painter,
        QRectF(column.left(), column.top(), column.width(), 14),
        day.label,
        _font(11, QFont.Weight.DemiBold),
        0.9,
        align=centre,
    )
    icon = _icon_pixmap(day.icon_name, 30, painter.device().devicePixelRatioF())
    painter.drawPixmap(QPointF(column.center().x() - 15, column.top() + 14), icon)
    temps = QRectF(column.left(), column.top() + 44, column.width(), 14)
    high_width = QFontMetricsF(_font(11, QFont.Weight.DemiBold)).horizontalAdvance(day.high + " ")
    low_width = QFontMetricsF(_font(11)).horizontalAdvance(day.low)
    left = column.center().x() - (high_width + low_width) / 2
    _text(
        painter,
        QRectF(left, temps.top(), high_width, 14),
        day.high,
        _font(11, QFont.Weight.DemiBold),
        1,
    )
    _text(
        painter, QRectF(left + high_width, temps.top(), low_width + 2, 14), day.low, _font(11), 0.6
    )


def _paint_status_dot(painter: QPainter, rect: QRectF, vm: ViewModel, t: float) -> None:
    """Top right: a softly pulsing dot while updating, an amber one after an error."""
    centre = QPointF(rect.right() - PADDING, 24)
    painter.setPen(Qt.PenStyle.NoPen)
    if vm.busy:
        pulse = 0.5 + 0.5 * math.sin(t * 5)
        painter.setBrush(_rgba(_WHITE, 0.35 + 0.5 * pulse))
        painter.drawEllipse(centre, 3 + pulse, 3 + pulse)
    elif vm.status_is_error:
        painter.setBrush(_rgba(_ERROR, 0.95))
        painter.drawEllipse(centre, 3.5, 3.5)


def _text(
    painter: QPainter,
    box: QRectF,
    text: str,
    font: QFont,
    alpha: float,
    *,
    colour: Rgb = _WHITE,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
) -> None:
    """Text with a faint drop shadow, elided to fit: legible over any sky."""
    if not text:
        return
    painter.setFont(font)
    shown = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, box.width())
    painter.setPen(_rgba((0, 0, 0), 0.35 * alpha))
    painter.drawText(box.translated(0, 1), int(align), shown)
    painter.setPen(_rgba(colour, alpha))
    painter.drawText(box, int(align), shown)


@lru_cache(maxsize=16)
def _font(pixel_size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    return font


@lru_cache(maxsize=64)
def _icon_pixmap(name: str, size: int, dpr: float) -> QPixmap:
    """Icons rasterised once per size; re-rendering SVG every frame would be wasteful."""
    pixmap = QPixmap(QSize(size, size) * dpr)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(load_icon_svg(name))).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def _pen(colour: QColor, width: float, *, round_cap: bool = False) -> QPen:
    """Round caps for dots and rays; flat otherwise (much cheaper to rasterise)."""
    pen = QPen(colour, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap if round_cap else Qt.PenCapStyle.FlatCap)
    return pen


def _rgba(colour: Rgb, alpha: float) -> QColor:
    return QColor(colour[0], colour[1], colour[2], round(255 * min(1.0, max(0.0, alpha))))
