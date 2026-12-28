"""Rendering smoke tests: every kind of weather draws, and the pixels say roughly the right
thing. Exact looks are checked by eye; these catch crashes and regressions like a blank card."""

from dataclasses import replace
from datetime import date

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMenu

from desk_rain.core.alerts import Alert
from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui.card_painter import CARD_SIZE, day_column_at, day_column_rect, render_card
from desk_rain.gui.detail_layout import detail_layout
from desk_rain.gui.detail_painter import (
    chart_layout,
    labelled_hours,
    render_chart,
    render_foreground,
    render_frame,
)
from desk_rain.gui.detail_view_model import to_detail_view_model
from desk_rain.gui.detail_window import (
    build_detail_window,
    show_place_name,
    show_window_state,
    toggle_maximized,
)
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


# --- Card click targets ----------------------------------------------------------------------


def test_day_columns_can_be_hit() -> None:
    width = CARD_SIZE.width()
    first, last = day_column_rect(0, 5, width), day_column_rect(4, 5, width)

    assert day_column_at(first.center().x(), first.center().y(), 5, width) == 0
    assert day_column_at(last.center().x(), last.center().y(), 5, width) == 4
    assert day_column_at(first.center().x(), 20, 5, width) is None  # the header, not a day
    assert day_column_at(10, 150, 0, width) is None  # no days loaded


# --- Detail window ---------------------------------------------------------------------------


@pytest.fixture
def detail_report(load_fixture) -> WeatherReport:
    forecast = parse_forecast(
        load_fixture("forecast_detail_imperial.json"),
        ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2),
    )
    return WeatherReport(make_location(39.74, -104.99, city="Denver"), forecast)


SIZE = QSize(1100, 900)


def _detail(report, day):
    vm = to_detail_view_model(ViewState(report=report), day)
    return vm, detail_layout(SIZE.width(), SIZE.height(), len(vm.days), len(vm.tiles))


@pytest.mark.parametrize("day", [None, date(2026, 12, 29)])
def test_detail_frames_render(qapp, detail_report, day) -> None:
    vm, layout = _detail(detail_report, day)

    foreground = render_foreground(vm, layout, SIZE, 1.5)
    frame = render_frame(vm.scene, 2.0, foreground, SIZE, 1.5)

    assert foreground.size() == frame.size() == SIZE * 1.5
    # The foreground is see-through between panels; the frame (sky included) is opaque.
    assert _pixel(foreground, 30, 300).alpha() == 0 or layout.hero[1] > 200
    assert all(_pixel(frame, x, y).alpha() == 255 for x, y in [(5, 5), (1640, 1340)])
    day_x, day_y, _, _ = layout.days[0]
    assert _pixel(foreground, round((day_x + 30) * 1.5), round((day_y + 4) * 1.5)).alpha() > 0


def test_sky_is_shaded_deeper_at_the_bottom(qapp, detail_report) -> None:
    vm, layout = _detail(detail_report, None)
    clear = SceneSpec(DayPhase.DAY, 0, Precipitation.NONE, 0, 0)
    empty = render_foreground(replace(vm, days=(), tiles=(), temperature="", condition="",
                                      summary="", when="", updated=""), layout, SIZE, 1.0)  # fmt: skip
    frame = render_frame(clear, 0, empty, SIZE, 1.0)

    def brightness(y: int) -> int:
        colour = _pixel(frame, 20, y)
        return colour.red() + colour.green() + colour.blue()

    assert brightness(890) < brightness(5)


def test_cross_fade_blends_the_old_and_new_skies(qapp, detail_report) -> None:
    vm, layout = _detail(detail_report, None)
    foreground = render_foreground(vm, layout, SIZE, 1.0)
    night = SceneSpec(DayPhase.NIGHT, 0, Precipitation.NONE, 0, 0)
    day = SceneSpec(DayPhase.DAY, 0, Precipitation.NONE, 0, 0)

    def top_blue(progress: float) -> int:
        frame = render_frame(
            day, 0, foreground, SIZE, 1.0, previous=(night, foreground), progress=progress
        )
        return _pixel(frame, 600, 6).blue()

    assert top_blue(0.0) < top_blue(0.5) < top_blue(1.0)


def test_hovered_day_is_highlighted(qapp, detail_report) -> None:
    vm, layout = _detail(detail_report, None)
    foreground = render_foreground(vm, layout, SIZE, 1.0)
    box = layout.days[1]
    x, y = round(box[0] + 6), round(box[1] + box[3] - 6)

    plain = render_frame(vm.scene, 0, foreground, SIZE, 1.0)
    hovered = render_frame(vm.scene, 0, foreground, SIZE, 1.0, hover=box)

    assert _pixel(hovered, x, y).lightness() > _pixel(plain, x, y).lightness()


def test_wet_hours_get_rain_bars(qapp, detail_report) -> None:
    vm = to_detail_view_model(ViewState(report=detail_report), date(2026, 12, 29))
    size = QSize(960, 180)
    _, bars = chart_layout(size.width(), size.height())
    chart = render_chart(vm, size, 1.0).toImage()
    step = bars.width() / 24

    def blue_at(hour: int) -> bool:
        colour = chart.pixelColor(
            round(bars.left() + (hour + 0.5) * step), round(bars.bottom() - 3)
        )
        return colour.alpha() > 0 and colour.blue() > colour.red() + 40

    assert blue_at(15)  # heavy snow in the afternoon
    assert not blue_at(3)  # dry before dawn


def test_chart_with_no_hours_is_blank(qapp) -> None:
    vm = to_detail_view_model(ViewState(), None)
    chart = render_chart(vm, QSize(300, 100), 1.0)
    assert _pixel(chart, 150, 50).alpha() == 0


def test_detail_window_is_borderless_with_its_own_controls(qtbot) -> None:
    widgets = build_detail_window()
    qtbot.addWidget(widgets.window)
    widgets.window.show()

    assert widgets.window.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert widgets.maximize_button.toolTip() == "Maximize"
    toggle_maximized(widgets)
    qtbot.waitUntil(widgets.window.isMaximized, timeout=2000)
    show_window_state(widgets)
    assert widgets.maximize_button.toolTip() == "Restore"


def test_long_place_names_are_elided(qtbot) -> None:
    widgets = build_detail_window()
    qtbot.addWidget(widgets.window)

    name = "Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogoch, GB " * 2
    show_place_name(widgets, name)

    assert len(widgets.place_button.text()) < len(name)
    assert widgets.place_button.toolTip().startswith("Llanfair")


@pytest.mark.parametrize(
    ("now_index", "expected"),
    [
        (None, [0, 3, 6, 9, 12, 15, 18, 21]),
        (12, [0, 3, 6, 9, 12, 15, 18, 21]),  # "Now" replaces the 12 PM label
        (13, [0, 3, 6, 9, 13, 15, 18, 21]),  # 12 PM is too close: dropped
        (23, [0, 3, 6, 9, 12, 15, 18, 21, 23]),
    ],
)
def test_chart_labels_never_crowd_now(now_index, expected) -> None:
    assert labelled_hours(24, now_index) == expected
