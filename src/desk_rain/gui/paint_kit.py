"""Small drawing helpers shared by every painter: colours, pens, fonts, shadowed text, icons."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from desk_rain.gui.icons import load_icon_svg
from desk_rain.gui.scene import Rgb

WHITE: Rgb = (255, 255, 255)


def draw_text(
    painter: QPainter,
    box: QRectF,
    text: str,
    font: QFont,
    alpha: float,
    *,
    colour: Rgb = WHITE,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
) -> None:
    """Text with a faint drop shadow, elided to fit: legible over any sky."""
    if not text:
        return
    painter.setFont(font)
    shown = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, box.width())
    painter.setPen(rgba((0, 0, 0), 0.35 * alpha))
    painter.drawText(box.translated(0, 1), int(align), shown)
    painter.setPen(rgba(colour, alpha))
    painter.drawText(box, int(align), shown)


@lru_cache(maxsize=16)
def make_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    return font


@lru_cache(maxsize=64)
def icon_pixmap(name: str, size: int, dpr: float) -> QPixmap:
    """Icons rasterised once per size; re-rendering SVG every frame would be wasteful."""
    pixmap = QPixmap(QSize(size, size) * dpr)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(load_icon_svg(name))).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def make_pen(colour: QColor, width: float, *, round_cap: bool = False) -> QPen:
    """Round caps for dots and rays; flat otherwise (much cheaper to rasterise)."""
    pen = QPen(colour, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap if round_cap else Qt.PenCapStyle.FlatCap)
    return pen


def rgba(colour: Rgb, alpha: float) -> QColor:
    return QColor(colour[0], colour[1], colour[2], round(255 * min(1.0, max(0.0, alpha))))
