"""Paints the animated sky (gradient, sun or moon, clouds, fog, rain, snow, wind, lightning).

Stateless: geometry comes from the pure ``scene`` module as a function of time, so any widget
can draw the sky at any size, every frame.
"""

import math
from functools import lru_cache

from PySide6.QtCore import QLineF, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)

from desk_rain.gui import scene
from desk_rain.gui.paint_kit import WHITE, make_pen, rgba
from desk_rain.gui.scene import DayPhase, Rgb, SceneSpec

# (position, darkening) stops for ``shaded`` skies: bright at the top, deeper further down.
SHADE_STOPS = ((0.0, 0.05), (0.3, 0.18), (1.0, 0.45))


def paint_sky(
    painter: QPainter, rect: QRectF, spec: SceneSpec, t: float, *, shaded: bool = False
) -> None:
    """The sky at time ``t``. A ``shaded`` sky darkens towards the bottom, so text on panels
    over it stays legible; it's built into the gradient, so it costs nothing extra."""
    width, height = rect.width(), rect.height()
    top, bottom = scene.sky_gradient(spec)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for position, darkening in SHADE_STOPS if shaded else ((0.0, 0.0), (1.0, 0.0)):
        colour = scene.blend(top, bottom, position)
        gradient.setColorAt(position, QColor(*(round(c * (1 - darkening)) for c in colour)))
    painter.fillRect(rect, gradient)

    painter.setPen(Qt.PenStyle.NoPen)
    for star in scene.stars(spec, t, width, height):
        painter.setBrush(rgba(WHITE, star.alpha))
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
        painter.fillRect(rect, rgba((235, 240, 255), 0.45 * flash))
        if flash > 0.3:
            bolt = QPolygonF([QPointF(x, y) for x, y in scene.bolt(strike, width, height)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(rgba((200, 215, 255), 0.35 * flash), 6))
            painter.drawPolyline(bolt)
            painter.setPen(QPen(rgba(WHITE, flash), 1.8))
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
        painter.setBrush(rgba((236, 240, 250), 0.95 * visibility))
        painter.drawPath(moon.subtracted(bite))
        return

    golden = spec.phase is DayPhase.GOLDEN
    core: Rgb = (255, 180, 100) if golden else (255, 222, 120)
    # Breathing glow and slowly turning rays: alive, but calm.
    breathe = 1 + 0.06 * math.sin(t * 0.8)
    _soft_ellipse(painter, centre, 110 * breathe, 110 * breathe, core, 0.45 * visibility)
    painter.setPen(make_pen(rgba(core, 0.22 * visibility), 2, round_cap=True))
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
    painter.setBrush(rgba((255, 236, 170) if golden else (255, 246, 205), visibility))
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


@lru_cache(maxsize=128)  # card and detail banner clouds together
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
        painter.setPen(make_pen(rgba((215, 228, 245), level / 5), 1.2))
        painter.drawLines(lines)


def _paint_flakes(painter: QPainter, flakes: list[scene.Flake]) -> None:
    buckets: dict[tuple[int, int], list[QPointF]] = {}
    for flake in flakes:
        key = (round(flake.radius * 2), round(flake.alpha * 4))
        buckets.setdefault(key, []).append(QPointF(flake.x, flake.y))
    for (diameter, level), points in buckets.items():
        painter.setPen(make_pen(rgba(WHITE, level / 4), max(1, diameter), round_cap=True))
        painter.drawPoints(QPolygonF(points))


def _paint_gusts(painter: QPainter, gusts: list[scene.Gust]) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for gust in gusts:
        path = QPainterPath(QPointF(gust.x, gust.y))
        path.quadTo(
            QPointF(gust.x + gust.length / 2, gust.y + gust.bend),
            QPointF(gust.x + gust.length, gust.y),
        )
        painter.setPen(make_pen(rgba(WHITE, gust.alpha), 1.3))
        painter.drawPath(path)


def _soft_ellipse(
    painter: QPainter, centre: QPointF, rx: float, ry: float, colour: Rgb, alpha: float
) -> None:
    """An ellipse that fades out towards its edge: clouds, glow and fog are built from these."""
    gradient = QRadialGradient(centre, max(rx, ry))
    gradient.setColorAt(0, rgba(colour, alpha))
    gradient.setColorAt(0.55, rgba(colour, alpha * 0.6))
    gradient.setColorAt(1, rgba(colour, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(centre, rx, ry)
