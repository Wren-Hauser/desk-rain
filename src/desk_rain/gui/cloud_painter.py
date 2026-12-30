"""Paints the detail window's cloud panel: the sky at one hour, with its low, mid and high
clouds, over a timeline to scrub. Stateless, like the other painters.

The two hours around the position are cross-faded (light, sun, rain), while the clouds
themselves are blended by ``cloud_scene``, so nothing jumps while scrubbing.
"""

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QLinearGradient, QPainter, QPainterPath, QPolygonF

from desk_rain.gui import scene
from desk_rain.gui.cloud_player import track_x
from desk_rain.gui.cloud_scene import (
    CloudMoment,
    CloudsView,
    moment_at,
    nearest_hour,
)
from desk_rain.gui.detail_layout import CloudBoxes
from desk_rain.gui.paint_kit import WHITE, draw_text, make_font, make_pen, rgba
from desk_rain.gui.sky_painter import paint_backdrop, paint_clouds, paint_weather

COLOUR_STEPS = 4  # cloud colours between two hours, so sprites can be reused while scrubbing
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


@dataclass(frozen=True, slots=True)
class CloudFrame:
    """What the panel shows in one frame."""

    view: CloudsView  # with at least one hour
    boxes: CloudBoxes
    position: float
    follows_now: bool
    playing: bool
    travel: float


def paint_cloud_panel(painter: QPainter, frame: CloudFrame, t: float, radius: float) -> None:
    """Draw the panel at time ``t``. Respects the painter's opacity, for cross-fades."""
    x, y, width, height = frame.boxes.panel
    moment = moment_at(frame.view.hours, frame.position)
    outline = QPainterPath()
    outline.addRoundedRect(
        QRectF(x, y, width, height).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius
    )

    painter.save()
    painter.setClipPath(outline)
    painter.translate(x, y)
    _paint_sky(painter, moment, frame.travel, t, width, height)
    _paint_scrims(painter, width, height)
    painter.restore()

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(make_pen(rgba(WHITE, 0.2), 1))
    painter.drawPath(outline)
    _paint_labels(painter, frame, moment)
    _paint_play_button(painter, frame)
    _paint_track(painter, frame)


def _paint_sky(
    painter: QPainter, moment: CloudMoment, travel: float, t: float, width: float, height: float
) -> None:
    rect = QRectF(0, 0, width, height)
    opacity = painter.opacity()
    before, after = moment.before.scene, moment.after.scene
    changing = moment.blend > 0 and before != after

    paint_backdrop(painter, rect, before, t)
    if changing:
        painter.setOpacity(opacity * moment.blend)
        paint_backdrop(painter, rect, after, t)

    step = round(moment.blend * COLOUR_STEPS) / COLOUR_STEPS
    colour = scene.blend(scene.cloud_colour(before), scene.cloud_colour(after), step)
    painter.setOpacity(opacity)
    paint_clouds(painter, scene.clouds(moment.layers, travel, width, height), colour)

    painter.setOpacity(opacity * (1 - moment.blend) if changing else opacity)
    paint_weather(painter, rect, before, t)
    if changing:
        painter.setOpacity(opacity * moment.blend)
        paint_weather(painter, rect, after, t)
    painter.setOpacity(opacity)


def _paint_scrims(painter: QPainter, width: float, height: float) -> None:
    """Darken the top and bottom edges a little, for text over bright clouds."""
    for top, bottom, strengths in ((0, 44, (0.35, 0.0)), (height - 76, height, (0.0, 0.55))):
        gradient = QLinearGradient(0, top, 0, bottom)
        gradient.setColorAt(0, rgba((10, 16, 28), strengths[0]))
        gradient.setColorAt(1, rgba((10, 16, 28), strengths[1]))
        painter.fillRect(QRectF(0, top, width, bottom - top), gradient)


def _paint_labels(painter: QPainter, frame: CloudFrame, moment: CloudMoment) -> None:
    x, y, width, _ = frame.boxes.panel
    hour = nearest_hour(moment)
    title = QRectF(x + 16, y + 10, width - 32, 22)
    when = "Now" if frame.follows_now else hour.label
    draw_text(painter, title, f"Clouds  ·  {when}", make_font(15, QFont.Weight.DemiBold), 0.95)
    draw_text(painter, title, hour.cover_text, make_font(13), 0.9, align=_RIGHT)
    track_x_, track_y, track_width, _ = frame.boxes.track
    layers = QRectF(track_x_, track_y - 24, track_width, 16)
    draw_text(painter, layers, hour.layers_text, make_font(12), 0.9)


def _paint_play_button(painter: QPainter, frame: CloudFrame) -> None:
    x, y, width, height = frame.boxes.play
    centre = QPointF(x + width / 2, y + height / 2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(rgba(WHITE, 0.2))
    painter.drawEllipse(centre, width / 2, height / 2)
    painter.setBrush(rgba(WHITE, 0.95))
    if frame.playing:
        for offset in (-4.5, 1.5):
            painter.drawRect(QRectF(centre.x() + offset, centre.y() - 5, 3, 10))
    else:
        corners = ((-3.5, -5.5), (-3.5, 5.5), (6, 0))
        painter.drawPolygon(QPolygonF([centre + QPointF(dx, dy) for dx, dy in corners]))


def _paint_track(painter: QPainter, frame: CloudFrame) -> None:
    """The day as a strip, one cell per hour, whiter for cloudier; and where we are in it."""
    x, y, width, height = frame.boxes.track
    hours = frame.view.hours
    cell = width / len(hours)
    painter.setPen(Qt.PenStyle.NoPen)
    for index, hour in enumerate(hours):
        painter.setBrush(rgba(WHITE, 0.12 + 0.68 * hour.cover))
        painter.drawRect(QRectF(x + index * cell, y, cell - 1, height))
    knob = track_x(frame.position, x, width, len(hours))
    painter.setBrush(rgba((10, 16, 28), 0.6))
    painter.drawRoundedRect(QRectF(knob - 3.5, y - 5, 7, height + 10), 3.5, 3.5)
    painter.setBrush(rgba(WHITE, 1))
    painter.drawRoundedRect(QRectF(knob - 2, y - 3.5, 4, height + 7), 2, 2)
