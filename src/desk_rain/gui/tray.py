"""System tray icon: shows the current temperature, opens the card's menu, and carries
notifications."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from desk_rain.core.alerts import Alert
from desk_rain.gui.icons import icon_as_qicon
from desk_rain.gui.view_model import PLACEHOLDER, ViewModel

TRAY_ICON_SIZE = 64
NOTIFICATION_MS = 10_000


def build_tray(menu: QMenu) -> QSystemTrayIcon | None:
    """A tray icon sharing the card's menu, or None where there's no tray (some Linux
    desktops, and the offscreen test platform)."""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon(icon_as_qicon("partly-cloudy-day"), menu.parent())
    tray.setContextMenu(menu)
    tray.setToolTip("desk-rain")
    tray.show()
    return tray


def show_on_tray(tray: QSystemTrayIcon, view_model: ViewModel) -> None:
    if view_model.tray_text == PLACEHOLDER:
        tray.setIcon(icon_as_qicon("partly-cloudy-day"))
    else:
        tray.setIcon(temperature_icon(view_model.tray_text))
    tray.setToolTip(view_model.summary)


def notify(tray: QSystemTrayIcon, alert: Alert) -> None:
    tray.showMessage(
        alert.title, alert.message, QSystemTrayIcon.MessageIcon.Information, NOTIFICATION_MS
    )


def temperature_icon(text: str) -> QIcon:
    """The temperature as an icon: white with a dark outline, readable on light and dark
    taskbars alike, and as large as fits."""
    pixmap = QPixmap(TRAY_ICON_SIZE, TRAY_ICON_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(44 if len(text) <= 3 else 34)  # "49°" vs "-12°"

    path = QPainterPath()
    path.addText(QPointF(0, 0), font, text)
    # Centre the text's actual outline in the icon.
    bounds = path.boundingRect()
    target = QRectF(0, 0, TRAY_ICON_SIZE, TRAY_ICON_SIZE)
    path.translate(target.center() - bounds.center())

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(0, 0, 0, 200), 6))
    painter.drawPath(path)
    painter.fillPath(path, QColor("white"))
    painter.end()
    return QIcon(pixmap)
