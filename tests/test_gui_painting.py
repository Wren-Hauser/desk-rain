"""Rendering smoke tests: every kind of weather draws, and the pixels say roughly the right
thing. Exact looks are checked by eye; these catch crashes and regressions like a blank card."""

from dataclasses import replace

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMenu

from desk_rain.core.alerts import Alert
from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui.card_painter import CARD_SIZE, render_card
from desk_rain.gui.menu import SEPARATOR, MenuItem, fill_menu
from desk_rain.gui.scene import DayPhase, Precipitation, SceneSpec
from desk_rain.gui.tray import temperature_icon
from desk_rain.gui.view_model import ViewState, to_view_model

SCENES = {
    "clear day": SceneSpec(DayPhase.DAY, 0.0, Precipitation.NONE, 0, 0),
    "golden": SceneSpec(DayPhase.GOLDEN, 0.3, Precipitation.NONE, 0, 0.2),
    "clear night": SceneSpec(DayPhase.NIGHT, 0.0, Precipitation.NONE, 0, 0),
    "rain": SceneSpec(DayPhase.DAY, 0.9, Precipitation.RAIN, 1, 0.8),
    "sleet": SceneSpec(DayPhase.DAY, 0.9, Precipitation.SLEET, 0.6, -0.4),
    "snow": SceneSpec(DayPhase.NIGHT, 0.9, Precipitation.SNOW, 0.7, 0.1),
    "hail storm": SceneSpec(DayPhase.DAY, 1, Precipitation.HAIL, 1, 0.5, thunder=True),
    "fog": SceneSpec(DayPhase.DAY, 0.7, Precipitation.NONE, 0, 0, fog=True),
    "windy": SceneSpec(DayPhase.DAY, 0.2, Precipitation.NONE, 0, -1),
}


@pytest.fixture
def view_model(load_fixture):
    forecast = parse_forecast(
        load_fixture("forecast_full_imperial.json"), ForecastQuery(Units.IMPERIAL, 3, 2)
    )
    report = WeatherReport(make_location(39.74, -104.99, city="Denver", country="US"), forecast)
    return to_view_model(ViewState(report=report))


def _pixel(pixmap, x: int, y: int) -> QColor:
    return pixmap.toImage().pixelColor(x, y)


@pytest.mark.parametrize("name", SCENES)
@pytest.mark.parametrize("hover", [0.0, 0.5, 1.0])
def test_every_scene_renders(qapp, view_model, name, hover) -> None:
    frame = render_card(replace(view_model, scene=SCENES[name]), 3.7, hover, CARD_SIZE, 1.0)

    assert frame.size() == CARD_SIZE
    middle = _pixel(frame, 160, 110)
    assert middle.alpha() == 255
    assert not (middle.red() > 250 and middle.green() > 250 and middle.blue() > 250)  # not blank


def test_corners_are_transparent_for_the_rounded_card(qapp, view_model) -> None:
    frame = render_card(view_model, 0, 0, CARD_SIZE, 1.0)
    assert _pixel(frame, 0, 0).alpha() == 0
    assert _pixel(frame, CARD_SIZE.width() - 1, CARD_SIZE.height() - 1).alpha() == 0


def test_night_is_darker_than_day(qapp, view_model) -> None:
    def brightness(spec: SceneSpec) -> int:
        colour = _pixel(
            render_card(replace(view_model, scene=spec), 0, 0, CARD_SIZE, 1.0), 300, 200
        )
        return colour.red() + colour.green() + colour.blue()

    assert brightness(SCENES["clear night"]) < brightness(SCENES["clear day"])


def test_renders_at_high_dpi(qapp, view_model) -> None:
    frame = render_card(view_model, 0, 1, CARD_SIZE, 2.0)
    assert frame.width() == CARD_SIZE.width() * 2
    assert frame.devicePixelRatio() == 2.0


@pytest.mark.parametrize("text", ["7°", "49°", "-12°", "104°"])
def test_tray_icon_draws_the_temperature(qapp, text: str) -> None:
    image = temperature_icon(text).pixmap(64, 64).toImage()
    painted = sum(
        image.pixelColor(x, y).alpha() > 0 for x in range(0, 64, 2) for y in range(0, 64, 2)
    )
    assert painted > 100  # big enough to read


def test_menu_is_built_from_items(qapp) -> None:
    clicked: list[str] = []
    menu = QMenu()
    fill_menu(
        menu,
        (
            MenuItem("Refresh", lambda: clicked.append("refresh"), shortcut_hint="F5"),
            SEPARATOR,
            MenuItem("Places", children=(MenuItem("Paris", lambda: None, checked=True),)),
            MenuItem("Disabled", lambda: None, enabled=False),
        ),
    )
    refresh, separator, places, disabled = menu.actions()

    assert refresh.text() == "Refresh\tF5"
    assert separator.isSeparator()
    assert places.menu().actions()[0].isChecked()
    assert not disabled.isEnabled()
    refresh.trigger()
    assert clicked == ["refresh"]


def test_alert_record_is_plain_data() -> None:
    assert Alert("k", "t", "m") == Alert("k", "t", "m")
