"""WMO weather code -> bundled Meteocons icon (see ``icons/README.md`` for the source)."""

from importlib.resources import files
from types import MappingProxyType

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

UNKNOWN_ICON = "not-available"

# "{tod}" is filled with "day" or "night". Intensity picks the cloud cover: light = partly
# cloudy (sun/moon visible), moderate = overcast, heavy = no sun/moon at all.
_ICON_BY_CODE = MappingProxyType(
    {
        0: "clear-{tod}",
        1: "mostly-clear-{tod}",
        2: "partly-cloudy-{tod}",
        3: "overcast-{tod}",
        45: "fog-{tod}",
        48: "fog-{tod}",
        51: "partly-cloudy-{tod}-drizzle",
        53: "overcast-{tod}-drizzle",
        55: "drizzle",
        56: "partly-cloudy-{tod}-sleet",  # freezing drizzle
        57: "sleet",
        61: "partly-cloudy-{tod}-rain",
        63: "overcast-{tod}-rain",
        65: "extreme-rain",
        66: "overcast-{tod}-sleet",  # freezing rain
        67: "extreme-sleet",
        71: "partly-cloudy-{tod}-snow",
        73: "overcast-{tod}-snow",
        75: "extreme-snow",
        77: "snow",  # snow grains
        80: "partly-cloudy-{tod}-rain",
        81: "overcast-{tod}-rain",
        82: "extreme-rain",
        85: "partly-cloudy-{tod}-snow",
        86: "extreme-snow",
        95: "thunderstorms-{tod}-rain",
        96: "thunderstorms-{tod}-hail",
        97: "thunderstorms-extreme-{tod}-rain",
        99: "thunderstorms-extreme-{tod}-hail",
    }
)


def icon_name(weather_code: int, is_day: bool) -> str:
    """Pure: the bundled icon for a WMO code, with the day or night variant."""
    template = _ICON_BY_CODE.get(weather_code, UNKNOWN_ICON)
    return template.format(tod="day" if is_day else "night")


def load_icon_svg(name: str) -> bytes:
    # Read through importlib.resources so this also works from a zipped/frozen install.
    return (files("desk_rain.gui") / "icons" / f"{name}.svg").read_bytes()


def icon_as_qicon(name: str, size: int = 64) -> QIcon:
    """Rasterise an icon for places that need a QIcon (e.g. the window icon)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(load_icon_svg(name))).render(painter)
    painter.end()
    return QIcon(pixmap)
