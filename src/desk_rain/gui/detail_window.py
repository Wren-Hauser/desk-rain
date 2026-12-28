"""The detail window: a full-size view of the weather, one day at a time. Builds its widgets
and fills them from a ``DetailViewModel``; the controller in ``app.py`` connects the signals.

Top to bottom:
- ``banner``: the selected day's animated sky with the headline weather (``detail_painter``).
- A row of day buttons (``days``). Clicking one selects that day.
- ``chart``: that day hour by hour (``detail_painter``).
- ``tiles``: a grid of detail tiles (pressure, UV, air quality, ...).

It's an ordinary window with a title bar: it's for reading, so moving, resizing and
maximising should work the way they always do.
"""

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from desk_rain.gui.detail_view_model import DAYS_FETCHED, TILE_BUILDERS, DetailViewModel
from desk_rain.gui.icons import icon_as_qicon
from desk_rain.gui.paint_kit import icon_pixmap
from desk_rain.gui.scene import Rgb

DEFAULT_SIZE = QSize(1080, 900)  # fits a 1080p screen; centre_on shrinks it on smaller ones
MINIMUM_SIZE = QSize(900, 640)
BANNER_HEIGHT = 190
CHART_HEIGHT = 180
TILE_COLUMNS = 5
INITIAL_BACKDROP: Rgb = (14, 20, 30)
DAY_ICON_SIZE = 40
ATTRIBUTION = (
    "Weather data by Open-Meteo.com (CC BY 4.0). Air quality: Copernicus Atmosphere Monitoring"
    " Service, via Open-Meteo. Icons: Meteocons by Bas Milius."
)

# The colours follow the sky: see ``backdrop_colour``. Everything else is translucent white.
_STYLE = """
QWidget#detail {{ background: rgb{backdrop}; }}
QScrollArea, QWidget#content {{ background: transparent; border: none; }}
QLabel {{ color: rgba(255, 255, 255, 230); background: transparent; }}
QLabel#section {{ font-size: 15px; font-weight: 600; }}
QLabel#caption, QLabel#footer {{ color: rgba(255, 255, 255, 150); font-size: 12px; }}
QPushButton#day {{
    background: rgba(255, 255, 255, 12);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 14px;
}}
QPushButton#day:hover {{ background: rgba(255, 255, 255, 26); }}
QPushButton#day:checked {{
    background: rgba(255, 255, 255, 46);
    border: 1px solid rgba(255, 255, 255, 110);
}}
QLabel#dayName {{ font-size: 13px; font-weight: 600; }}
QLabel#dayTemps {{ font-size: 13px; }}
QLabel#dayChance {{ color: rgb(150, 200, 255); font-size: 11px; }}
QFrame#tile {{
    background: rgba(255, 255, 255, 14);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 14px;
}}
QLabel#tileTitle {{ color: rgba(255, 255, 255, 160); font-size: 12px; font-weight: 600; }}
QLabel#tileValue {{ font-size: 26px; font-weight: 300; }}
QLabel#tileCaption {{ color: rgba(255, 255, 255, 175); font-size: 12px; }}
QProgressBar#meter {{
    background: rgba(255, 255, 255, 30);
    border: none;
    border-radius: 2px;
    max-height: 4px;
    min-height: 4px;
}}
"""
_METER_CHUNK = "QProgressBar#meter::chunk {{ background: rgb{colour}; border-radius: 2px; }}"


@dataclass(frozen=True, slots=True)
class DayButton:
    button: QPushButton
    name: QLabel
    icon: QLabel
    temps: QLabel
    chance: QLabel


@dataclass(frozen=True, slots=True)
class TileWidgets:
    frame: QFrame
    title: QLabel
    value: QLabel
    caption: QLabel
    meter: QProgressBar


@dataclass(frozen=True, slots=True)
class DetailWindowWidgets:
    window: QWidget
    banner: QLabel
    days: tuple[DayButton, ...]
    day_group: QButtonGroup  # ids are day indexes
    chart_caption: QLabel
    chart: QLabel
    tiles: tuple[TileWidgets, ...]


def build_detail_window() -> DetailWindowWidgets:
    window = QWidget(None, Qt.WindowType.Window)
    window.setObjectName("detail")
    window.setWindowTitle("desk-rain")
    window.setWindowIcon(icon_as_qicon("partly-cloudy-day"))
    window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    window.setMinimumSize(MINIMUM_SIZE)
    window.resize(DEFAULT_SIZE)

    banner = _painted_label(BANNER_HEIGHT)
    content = QWidget(objectName="content")
    column = QVBoxLayout(content)
    column.setContentsMargins(24, 16, 24, 16)
    column.setSpacing(10)

    days_row = QHBoxLayout()
    days_row.setSpacing(10)
    day_group = QButtonGroup(window)
    days = tuple(_day_button() for _ in range(DAYS_FETCHED))
    for index, day in enumerate(days):
        day_group.addButton(day.button, index)
        days_row.addWidget(day.button)
    column.addLayout(days_row)

    chart_caption = QLabel(objectName="caption")
    column.addLayout(_section("Hour by hour", chart_caption))
    chart = _painted_label(CHART_HEIGHT)
    column.addWidget(chart)

    column.addLayout(_section("Details"))
    grid = QGridLayout()
    grid.setSpacing(12)
    tiles = tuple(_tile() for _ in TILE_BUILDERS)
    for index, tile in enumerate(tiles):
        grid.addWidget(tile.frame, index // TILE_COLUMNS, index % TILE_COLUMNS)
    for column_index in range(TILE_COLUMNS):
        grid.setColumnStretch(column_index, 1)
    column.addLayout(grid)

    footer = QLabel(ATTRIBUTION, objectName="footer", wordWrap=True)
    column.addWidget(footer)
    column.addStretch(1)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(content)

    layout = QVBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(banner)
    layout.addWidget(scroll, 1)

    widgets = DetailWindowWidgets(window, banner, days, day_group, chart_caption, chart, tiles)
    set_backdrop(widgets, INITIAL_BACKDROP)
    return widgets


def show_details(widgets: DetailWindowWidgets, vm: DetailViewModel) -> None:
    """Fill in everything but the painted banner and chart (the animation loop draws those)."""
    widgets.window.setWindowTitle(vm.window_title)
    dpr = widgets.window.devicePixelRatioF()
    for index, day in enumerate(widgets.days):
        if index >= len(vm.days):
            day.button.hide()
            continue
        tab = vm.days[index]
        day.button.show()
        day.button.setChecked(index == vm.selected_day)
        day.button.setAccessibleName(f"{tab.label}: high {tab.high}, low {tab.low}")
        day.name.setText(tab.label)
        day.icon.setPixmap(icon_pixmap(tab.icon_name, DAY_ICON_SIZE, dpr))
        day.temps.setText(f"<b>{tab.high}</b>&nbsp;&nbsp;<span style='color:#aab'>{tab.low}</span>")
        day.chance.setText(tab.precipitation)
    widgets.chart_caption.setText(vm.chart_caption)
    for tile, model in zip(widgets.tiles, vm.tiles, strict=False):
        tile.title.setText(model.title)
        tile.value.setText(model.value)
        tile.caption.setText(model.caption)
        if model.meter is None:
            tile.meter.setVisible(False)
        else:
            tile.meter.setVisible(True)
            tile.meter.setValue(round(model.meter * 100))
            tile.meter.setStyleSheet(_METER_CHUNK.format(colour=model.meter_colour))
    for tile in widgets.tiles[len(vm.tiles) :]:
        tile.frame.hide()


def set_backdrop(widgets: DetailWindowWidgets, colour: Rgb) -> None:
    """Restyle for a new sky colour. Restyling is slow-ish, so only call it on a change."""
    widgets.window.setStyleSheet(_STYLE.format(backdrop=colour))


def reveal_details(widgets: DetailWindowWidgets) -> None:
    window = widgets.window
    if window.isMinimized():
        window.showNormal()
    window.show()
    window.raise_()
    window.activateWindow()


def centre_on(widgets: DetailWindowWidgets, area: tuple[int, int, int, int]) -> None:
    """Centre the window in a screen area (x, y, width, height), shrinking it to fit."""
    x, y, width, height = area
    window = widgets.window
    size = window.size().boundedTo(QSize(width, height))
    window.resize(size)
    window.move(x + (width - size.width()) // 2, y + (height - size.height()) // 2)


def _painted_label(height: int) -> QLabel:
    """A label that shows a painted pixmap and never asks for the pixmap's size, so the
    layout (not the last frame) decides how wide it is."""
    label = QLabel()
    label.setFixedHeight(height)
    label.setMinimumWidth(1)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    return label


def _section(title: str, caption: QLabel | None = None) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(0, 6, 0, 0)
    row.addWidget(QLabel(title, objectName="section"))
    row.addStretch(1)
    if caption is not None:
        row.addWidget(caption)
    return row


def _day_button() -> DayButton:
    button = QPushButton(objectName="day")
    button.setCheckable(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumHeight(104)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    labels = [QLabel(objectName=name) for name in ("dayName", "dayIcon", "dayTemps", "dayChance")]
    stack = QVBoxLayout(button)
    stack.setContentsMargins(6, 10, 6, 10)
    stack.setSpacing(4)
    for label in labels:
        # Clicks go through the labels to the button.
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stack.addWidget(label)
    return DayButton(button, *labels)


def _tile() -> TileWidgets:
    frame = QFrame(objectName="tile")
    frame.setMinimumHeight(110)
    title = QLabel(objectName="tileTitle")
    value = QLabel(objectName="tileValue")
    caption = QLabel(objectName="tileCaption", wordWrap=True)
    caption.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    meter = QProgressBar(objectName="meter", textVisible=False)
    meter.setRange(0, 100)
    stack = QVBoxLayout(frame)
    stack.setContentsMargins(14, 12, 14, 12)
    stack.setSpacing(4)
    stack.addWidget(title)
    stack.addWidget(value)
    stack.addWidget(meter)
    stack.addWidget(caption, 1)
    return TileWidgets(frame, title, value, caption, meter)
