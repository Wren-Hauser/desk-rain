"""Settings dialog: default location, units and desktop behaviour, saved to the shared config
file.

The mapping between config and form is pure (``initial_choice`` / ``settings_updates``); the
dialog builder only lays out widgets and reads them back.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QWidget,
)

from desk_rain.core.config import Config, ConfigUpdates
from desk_rain.core.models import Units


class LocationMode(StrEnum):
    AUTOMATIC = "automatic"  # IP address
    CITY = "city"
    COORDINATES = "coordinates"  # only offered when the config file already has them


@dataclass(frozen=True, slots=True)
class SettingsChoice:
    location_mode: LocationMode
    city: str
    units: Units
    always_on_top: bool = False
    animations: bool = True
    notifications: bool = True


_LOCATION_LABELS = {
    LocationMode.AUTOMATIC: "Detect automatically (from your IP address)",
    LocationMode.CITY: "City",
    LocationMode.COORDINATES: "Coordinates from the config file",
}
_UNIT_LABELS = {Units.IMPERIAL: "Imperial (°F, mph, in)", Units.METRIC: "Metric (°C, km/h, mm)"}


def initial_choice(config: Config) -> SettingsChoice:
    """Pure: the form's starting values. Coordinates win over city, as everywhere else."""
    if config.latitude is not None:
        mode = LocationMode.COORDINATES
    elif config.city:
        mode = LocationMode.CITY
    else:
        mode = LocationMode.AUTOMATIC
    return SettingsChoice(
        mode,
        config.city or "",
        config.units or Units.IMPERIAL,
        always_on_top=bool(config.always_on_top),
        animations=config.animations is not False,  # on unless turned off
        notifications=config.notifications is not False,
    )


def settings_updates(choice: SettingsChoice) -> ConfigUpdates:
    """Pure: the config changes for a submitted form. Keys set to None are removed."""
    updates: dict[tuple[str, str], str | float | bool | None] = {
        ("display", "units"): choice.units.value,
        ("desktop", "always_on_top"): choice.always_on_top,
        ("desktop", "animations"): choice.animations,
        ("desktop", "notifications"): choice.notifications,
    }
    if choice.location_mode is LocationMode.AUTOMATIC:
        updates |= {("location", key): None for key in ("city", "latitude", "longitude")}
    elif choice.location_mode is LocationMode.CITY:
        # Coordinates would take precedence over the city, so drop them.
        updates |= {
            ("location", "city"): choice.city.strip(),
            ("location", "latitude"): None,
            ("location", "longitude"): None,
        }
    return updates  # COORDINATES: location is left exactly as the user wrote it


def build_settings_dialog(
    parent: QWidget | None, config: Config
) -> tuple[QDialog, Callable[[], SettingsChoice]]:
    """Return the (unshown) dialog and a function that reads the user's choice from it."""
    choice = initial_choice(config)
    dialog = QDialog(parent)
    dialog.setWindowTitle("Settings")

    location_mode = QComboBox()
    modes = [LocationMode.AUTOMATIC, LocationMode.CITY]
    if choice.location_mode is LocationMode.COORDINATES:
        modes.append(LocationMode.COORDINATES)
        location_mode.setToolTip(f"{config.latitude}, {config.longitude}")
    # Qt hands item data back as plain str, so store .value and convert back when reading.
    for mode in modes:
        location_mode.addItem(_LOCATION_LABELS[mode], mode.value)
    location_mode.setCurrentIndex(modes.index(choice.location_mode))

    city = QLineEdit(choice.city, placeholderText="e.g. London")
    units = QComboBox()
    for unit in Units:
        units.addItem(_UNIT_LABELS[unit], unit.value)
    units.setCurrentIndex(list(Units).index(choice.units))
    always_on_top = QCheckBox("Keep above other windows", checked=choice.always_on_top)
    animations = QCheckBox("Animate the sky (turn off to save battery)", checked=choice.animations)
    notifications = QCheckBox(
        "Notify me about rain soon and severe weather", checked=choice.notifications
    )

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)

    def read_choice() -> SettingsChoice:
        return SettingsChoice(
            LocationMode(location_mode.currentData()),
            city.text(),
            Units(units.currentData()),
            always_on_top=always_on_top.isChecked(),
            animations=animations.isChecked(),
            notifications=notifications.isChecked(),
        )

    def sync_enabled_state() -> None:
        # The city box only matters in City mode, and City mode needs a name to be saved.
        in_city_mode = location_mode.currentData() == LocationMode.CITY
        city.setEnabled(in_city_mode)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            not in_city_mode or bool(city.text().strip())
        )

    location_mode.currentIndexChanged.connect(sync_enabled_state)
    city.textChanged.connect(sync_enabled_state)
    sync_enabled_state()

    form = QFormLayout(dialog)
    form.addRow("Default location", location_mode)
    form.addRow("City", city)
    form.addRow("Units", units)
    form.addRow("Window", always_on_top)
    form.addRow("", animations)
    form.addRow("", notifications)
    form.addRow(buttons)
    return dialog, read_choice
