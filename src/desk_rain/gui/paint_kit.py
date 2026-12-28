"""Small drawing helpers shared by every painter: colours, pens, fonts, shadowed text, icons."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QPainter, QPen, QPixmap, QPolygonF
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
    wrap: bool = False,
) -> None:
    """Text with a faint drop shadow, legible over any sky. One line elided to fit, or with
    ``wrap``, word-wrapped within ``box`` (clipped at its bottom)."""
    if not text:
        return
    painter.setFont(font)
    flags = int(align)
    if wrap:
        flags |= int(Qt.TextFlag.TextWordWrap)
        shown = text
    else:
        shown = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, box.width())
    painter.setPen(rgba((0, 0, 0), 0.35 * alpha))
    painter.drawText(box.translated(0, 1), flags, shown)
    painter.setPen(rgba(colour, alpha))
    painter.drawText(box, flags, shown)


@lru_cache(maxsize=32)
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


# Line glyphs on a 16-unit grid: (polylines, rectangles). Lines sit on half units so 1-unit
# strokes stay crisp at 100% scaling.
GLYPHS = {
    "minimize": ((((4, 8.5), (12, 8.5)),), ()),
    "maximize": ((), ((4.5, 4.5, 7, 7),)),
    "restore": (
        (((6.5, 6.5), (6.5, 4.5), (11.5, 4.5), (11.5, 9.5), (9.5, 9.5)),),
        ((4.5, 6.5, 5, 5),),
    ),
    "close": ((((4.5, 4.5), (11.5, 11.5)), ((11.5, 4.5), (4.5, 11.5))), ()),
    "caret": ((((4, 6.5), (8, 10.5), (12, 6.5)),), ()),
}


@lru_cache(maxsize=16)
def glyph_icon(name: str, stroke: float = 1.0) -> QIcon:
    """A small white line icon from ``GLYPHS`` (window controls, the place caret), drawn at a
    few scales so it's sharp on any display."""
    lines, rectangles = GLYPHS[name]
    icon = QIcon()
    for scale in (1, 2, 3):
        pixmap = QPixmap(16 * scale, 16 * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(scale, scale)
        pen = make_pen(QColor(WHITE[0], WHITE[1], WHITE[2]), stroke, round_cap=True)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        for points in lines:
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
        for x, y, width, height in rectangles:
            painter.drawRect(QRectF(x, y, width, height))
        painter.end()
        icon.addPixmap(pixmap)
    return icon
