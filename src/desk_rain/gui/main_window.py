"""Builds the main window and paints a ``ViewModel`` onto it. No behaviour: the controller in
``app.py`` connects the widgets' signals."""

from dataclasses import dataclass

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QFont, QPalette
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from desk_rain.gui.icons import icon_as_qicon, load_icon_svg
from desk_rain.gui.view_model import ViewModel

ICON_SIZE = 128
ATTRIBUTION_HTML = (
    'Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a> · '
    'Icons: <a href="https://github.com/basmilius/weather-icons">Meteocons</a> by Bas Milius'
)


@dataclass(frozen=True, slots=True)
class MainWindowWidgets:
    window: QMainWindow
    search_field: QLineEdit
    my_location_button: QPushButton
    refresh_button: QPushButton
    settings_button: QPushButton
    icon: QSvgWidget
    temperature: QLabel
    condition: QLabel
    feels_like: QLabel
    location: QLabel
    details: QLabel
    updated: QLabel
    status: QLabel


def build_main_window() -> MainWindowWidgets:
    window = QMainWindow()
    window.setWindowTitle("desk-rain")
    window.setWindowIcon(icon_as_qicon("partly-cloudy-day"))

    search_field = QLineEdit(placeholderText="Search for a place and press Enter")
    search_field.setClearButtonEnabled(True)
    my_location_button = QPushButton("My location")
    my_location_button.setToolTip("Go back to your default location")
    refresh_button = QPushButton("Refresh")
    refresh_button.setToolTip("Fetch fresh data (F5)")
    settings_button = QPushButton("Settings…")

    icon = QSvgWidget()
    icon.setFixedSize(ICON_SIZE, ICON_SIZE)
    temperature = _label(point_size=40, bold=True)
    condition = _label(point_size=14)
    feels_like = _label(secondary=True)
    location = _label(point_size=12, bold=True)
    details = _label()
    updated = _label(secondary=True)
    status = _label()
    status.setWordWrap(True)
    attribution = _label(secondary=True)
    attribution.setText(ATTRIBUTION_HTML)
    attribution.setOpenExternalLinks(True)

    toolbar = QHBoxLayout()
    toolbar.addWidget(search_field, stretch=1)
    for button in (my_location_button, refresh_button, settings_button):
        toolbar.addWidget(button)

    # Icon on the left; temperature, condition and "feels like" stacked beside it.
    current = QGridLayout()
    current.addWidget(icon, 0, 0, 3, 1)
    current.addWidget(temperature, 0, 1)
    current.addWidget(condition, 1, 1)
    current.addWidget(feels_like, 2, 1)
    current.setColumnStretch(1, 1)

    layout = QVBoxLayout()
    layout.addLayout(toolbar)
    layout.addSpacing(12)
    layout.addWidget(location)
    layout.addLayout(current)
    for widget in (details, updated, status):
        layout.addWidget(widget)
    layout.addStretch(1)
    layout.addWidget(attribution)

    central = QWidget()
    central.setLayout(layout)
    window.setCentralWidget(central)
    window.resize(560, 330)

    return MainWindowWidgets(
        window=window,
        search_field=search_field,
        my_location_button=my_location_button,
        refresh_button=refresh_button,
        settings_button=settings_button,
        icon=icon,
        temperature=temperature,
        condition=condition,
        feels_like=feels_like,
        location=location,
        details=details,
        updated=updated,
        status=status,
    )


def show_view_model(widgets: MainWindowWidgets, view_model: ViewModel) -> None:
    # Reload the SVG only when the icon changes; repainting the same one would flicker.
    if widgets.icon.property("icon_name") != view_model.icon_name:
        widgets.icon.load(QByteArray(load_icon_svg(view_model.icon_name)))
        widgets.icon.setProperty("icon_name", view_model.icon_name)
    widgets.icon.setAccessibleName(view_model.condition or "Weather icon")

    for label, text in (
        (widgets.temperature, view_model.temperature),
        (widgets.condition, view_model.condition),
        (widgets.feels_like, view_model.feels_like),
        (widgets.location, view_model.location),
        (widgets.details, view_model.details),
        (widgets.updated, view_model.updated),
        (widgets.status, view_model.status),
    ):
        label.setText(text)
    widgets.status.setStyleSheet("color: #c0392b;" if view_model.status_is_error else "")

    for control in (widgets.search_field, widgets.refresh_button, widgets.settings_button):
        control.setEnabled(not view_model.busy)
    widgets.my_location_button.setEnabled(view_model.can_return_to_my_location)


def _label(*, point_size: int | None = None, bold: bool = False, secondary: bool = False) -> QLabel:
    label = QLabel()
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    font = QFont(label.font())
    if point_size:
        font.setPointSize(point_size)
    font.setBold(bold)
    label.setFont(font)
    if secondary:
        # Muted but readable: the theme's own text colour at reduced opacity, so it works in
        # light and dark themes (a disabled label would be too faint and unselectable).
        palette = label.palette()
        muted = palette.color(QPalette.ColorRole.WindowText)
        muted.setAlphaF(0.7)
        palette.setColor(QPalette.ColorRole.WindowText, muted)
        label.setPalette(palette)
    return label
