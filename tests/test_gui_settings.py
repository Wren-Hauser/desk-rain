from dataclasses import replace

import pytest
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialogButtonBox, QLineEdit

from desk_rain.core.config import Config, parse_config, update_config_text
from desk_rain.core.models import Units
from desk_rain.gui.settings_dialog import (
    LocationMode,
    SettingsChoice,
    build_settings_dialog,
    initial_choice,
    settings_updates,
)


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        (Config(), SettingsChoice(LocationMode.AUTOMATIC, "", Units.IMPERIAL)),
        (Config(city="Paris", units=Units.METRIC), SettingsChoice(LocationMode.CITY, "Paris", Units.METRIC)),
        (Config(city="Paris", latitude=1, longitude=2), SettingsChoice(LocationMode.COORDINATES, "Paris", Units.IMPERIAL)),
    ],
)  # fmt: skip
def test_initial_choice(config: Config, expected: SettingsChoice) -> None:
    assert initial_choice(config) == expected


def test_desktop_options_default_to_on_except_always_on_top() -> None:
    choice = initial_choice(Config())
    assert (choice.always_on_top, choice.animations, choice.notifications) == (False, True, True)
    choice = initial_choice(Config(always_on_top=True, animations=False, notifications=False))
    assert (choice.always_on_top, choice.animations, choice.notifications) == (True, False, False)


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        (SettingsChoice(LocationMode.AUTOMATIC, "ignored", Units.METRIC), Config(units=Units.METRIC)),
        (SettingsChoice(LocationMode.CITY, " Oslo ", Units.IMPERIAL), Config(city="Oslo", units=Units.IMPERIAL)),
        (SettingsChoice(LocationMode.COORDINATES, "", Units.IMPERIAL), Config(latitude=1.0, longitude=2.0, units=Units.IMPERIAL)),
    ],
)  # fmt: skip
def test_settings_updates_applied_to_a_config(choice: SettingsChoice, expected: Config) -> None:
    """End to end through the TOML: starting from a file that has coordinates set."""
    start = "[location]\nlatitude = 1.0\nlongitude = 2.0\n"
    desktop_defaults = {"always_on_top": False, "animations": True, "notifications": True}
    expected = replace(expected, **desktop_defaults)
    assert parse_config(update_config_text(start, settings_updates(choice))) == expected


def test_dialog_reads_back_the_users_choice(qtbot) -> None:
    dialog, read_choice = build_settings_dialog(None, Config())
    qtbot.addWidget(dialog)
    mode, units = dialog.findChildren(QComboBox)
    city = dialog.findChild(QLineEdit)
    ok = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)

    assert not city.isEnabled()
    mode.setCurrentIndex(mode.findData(LocationMode.CITY.value))
    assert city.isEnabled()
    assert not ok.isEnabled()  # City mode needs a name

    city.setText("Oslo")
    units.setCurrentIndex(units.findData(Units.METRIC.value))
    always_on_top, animations, _notifications = dialog.findChildren(QCheckBox)
    always_on_top.setChecked(True)
    animations.setChecked(False)

    assert ok.isEnabled()
    assert read_choice() == SettingsChoice(
        LocationMode.CITY, "Oslo", Units.METRIC, always_on_top=True, animations=False
    )


def test_coordinates_option_only_when_configured(qtbot) -> None:
    def modes(config: Config) -> list[str]:
        dialog, _ = build_settings_dialog(None, config)
        qtbot.addWidget(dialog)
        combo = dialog.findChildren(QComboBox)[0]
        return [combo.itemData(i) for i in range(combo.count())]

    assert LocationMode.COORDINATES.value not in modes(Config())
    assert LocationMode.COORDINATES.value in modes(Config(latitude=1, longitude=2))
