"""The detail window's cloud panel: cloud data by height, scrubbing and playing, and painting."""

from dataclasses import replace
from datetime import date

import pytest
from PySide6.QtCore import QSize

from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui.cloud_painter import CloudFrame
from desk_rain.gui.cloud_player import (
    CloudPlayer,
    advance,
    position_at,
    scrub_to,
    shown_position,
    toggle_playing,
    track_x,
)
from desk_rain.gui.cloud_scene import (
    MIDDAY,
    CloudsView,
    clouds_view,
    moment_at,
)
from desk_rain.gui.detail_animation import start_detail_animation
from desk_rain.gui.detail_layout import detail_layout
from desk_rain.gui.detail_painter import render_foreground, render_frame
from desk_rain.gui.detail_view_model import to_detail_view_model
from desk_rain.gui.detail_window import build_detail_window
from desk_rain.gui.scene import CloudKind, CloudLayers, DayPhase, cloud_veil, clouds
from desk_rain.gui.view_model import ViewState

TOMORROW = date(2026, 12, 29)
QUERY = ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2)


@pytest.fixture
def forecast(load_fixture):
    """Today: high cloud at midnight, clear by noon, low cloud by the last hour."""
    payload = load_fixture("forecast_detail_imperial.json")
    hourly = payload["hourly"]
    rest = [0] * (len(hourly["time"]) - 24)
    hourly["cloud_cover_low"] = [0] * 13 + [10 * step for step in range(11)] + rest
    hourly["cloud_cover_mid"] = [0] * 24 + rest
    hourly["cloud_cover_high"] = [100] * 6 + [0] * 18 + rest
    return parse_forecast(payload, QUERY)


def _view(forecast, index: int = 0) -> CloudsView:
    day = forecast.daily[index]
    hours = [hour for hour in forecast.hourly if hour.time.date() == day.day]
    now = forecast.current.observed_at if index == 0 else None
    return clouds_view(hours, day, Units.IMPERIAL, now)


# --- Data ------------------------------------------------------------------------------------


def test_layers_and_light_follow_the_hour(forecast) -> None:
    hours = _view(forecast).hours

    assert hours[0].layers == CloudLayers(high=1.0)
    assert hours[0].layers_text == "High 100%  ·  Mid 0%  ·  Low 0%"
    assert hours[23].layers.low == 1.0
    # Sunrise is 7:20 AM and sunset 4:43 PM.
    phases = [hours[hour].scene.phase for hour in (0, 7, 12, 17, 23)]
    assert phases == [
        DayPhase.NIGHT,
        DayPhase.GOLDEN,
        DayPhase.DAY,
        DayPhase.GOLDEN,
        DayPhase.NIGHT,
    ]


def test_starts_now_today_and_at_midday_on_other_days(forecast) -> None:
    assert _view(forecast).start == pytest.approx(14.25)  # observed at 2:15 PM
    assert _view(forecast, 1).start == MIDDAY
    assert clouds_view((), forecast.daily[0], Units.IMPERIAL, None) == CloudsView()


def test_without_layers_all_cloud_is_drawn_low(load_fixture) -> None:
    forecast = parse_forecast(load_fixture("forecast_detail_imperial.json"), QUERY)
    hour = _view(forecast).hours[0]

    assert hour.layers == CloudLayers(low=hour.cover) == CloudLayers(low=0.4)
    assert hour.layers_text == ""


def test_high_cloud_blocks_less_light_than_low() -> None:
    assert cloud_veil(CloudLayers()) == 0
    assert cloud_veil(CloudLayers(high=1)) < cloud_veil(CloudLayers(mid=1))
    assert cloud_veil(CloudLayers(mid=1)) < cloud_veil(CloudLayers(low=1)) == 1


def test_moments_blend_the_hours_around_them(forecast) -> None:
    hours = _view(forecast).hours

    assert moment_at(hours, 14.5).layers.low == pytest.approx(0.15)
    assert moment_at(hours, 99).layers == hours[-1].layers  # clamped to the day


def test_clouds_fade_in_as_cover_grows(forecast) -> None:
    hours = _view(forecast).hours

    def puffs(position: float):
        placed = clouds(moment_at(hours, position).layers, 0, 370, 300)
        return [cloud for cloud in placed if cloud.kind is CloudKind.PUFF]

    assert not puffs(12)
    strength = [sum(cloud.alpha for cloud in puffs(13 + step / 10)) for step in range(101)]
    assert strength == sorted(strength)
    # Smoothly: no step adds more than a fraction of one cloud.
    assert max(b - a for a, b in zip(strength, strength[1:], strict=False)) < 0.2


# --- Scrubbing and playing -------------------------------------------------------------------


def test_playing_runs_to_the_end_then_starts_over(forecast) -> None:
    view = _view(forecast)
    player = toggle_playing(CloudPlayer(), view)
    assert player.position == view.start

    ended = advance(player, view, 60)
    assert (ended.position, ended.playing) == (23, False)
    assert toggle_playing(ended, view).position == 0
    assert not toggle_playing(player, view).playing


def test_scrubbing_pauses_and_snaps_back_to_now(forecast) -> None:
    view = _view(forecast)
    playing = toggle_playing(CloudPlayer(), view)

    away = scrub_to(playing, view, 5)
    assert (away.position, away.playing, away.scrubbing) == (5, False, True)
    assert scrub_to(away, view, view.start + 0.2).position is None
    # Another day has no "now" to snap to.
    assert scrub_to(CloudPlayer(), _view(forecast, 1), MIDDAY).position == MIDDAY


def test_clouds_drift_with_the_wind_and_scrub_back_and_forth(forecast) -> None:
    view = _view(forecast)
    calm = CloudPlayer(position=10)
    wind = view.hours[10].scene.wind

    assert advance(calm, view, 1).travel * wind > 0
    assert advance(calm, view, 1, animated=False).travel == 0
    forward, back = scrub_to(calm, view, 12), scrub_to(calm, view, 8)
    assert forward.travel * back.travel < 0


def test_track_positions_round_trip() -> None:
    for position in (0, 7.25, 23):
        assert position_at(track_x(position, 50, 300, 24), 50, 300, 24) == pytest.approx(position)
    assert (position_at(-500, 50, 300, 24), position_at(5000, 50, 300, 24)) == (0, 23)


# --- Painting and the frame loop -------------------------------------------------------------


@pytest.fixture
def view_model(forecast):
    report = WeatherReport(make_location(39.74, -104.99, city="Denver"), forecast)
    return to_detail_view_model(ViewState(report=report), None)


def test_the_panel_shows_the_light_at_its_hour(qapp, view_model) -> None:
    size = QSize(1100, 900)
    layout = detail_layout(1100, 900, len(view_model.days), len(view_model.tiles))
    foreground = render_foreground(view_model, layout, size, 1.0)
    x, y, width, height = layout.clouds.panel

    def lightness(position: float) -> int:
        panel = CloudFrame(view_model.clouds, layout.clouds, position, False, False, 0.0)
        frame = render_frame(view_model.scene, 0, foreground, size, 1.0, clouds=panel)
        return frame.toImage().pixelColor(round(x + width / 2), round(y + height * 0.7)).lightness()

    assert lightness(2) < lightness(7) < lightness(12)


@pytest.fixture
def loop(qtbot, view_model):
    """The window's frame loop with a pretend mouse button: ``held[0]``."""
    widgets = build_detail_window()
    qtbot.addWidget(widgets.window)
    held = [True]
    animator = start_detail_animation(widgets, mouse_held=lambda: held[0])
    animator.show(view_model)
    widgets.window.show()
    size = widgets.canvas.size()
    boxes = detail_layout(
        size.width(), size.height(), len(view_model.days), len(view_model.tiles)
    ).clouds
    return animator, boxes, held


def test_pressing_the_panel_scrubs_until_released(loop, view_model) -> None:
    animator, boxes, held = loop
    left, top, width, _ = boxes.track

    assert animator.press_clouds(track_x(4, left, width, 24), top)
    player = animator.state().clouds
    assert player.scrubbing and shown_position(player, view_model.clouds) == pytest.approx(4)

    held[0] = False
    animator.redraw_now()
    assert not animator.state().clouds.scrubbing


def test_releasing_a_scrub_is_not_a_click(loop) -> None:
    animator, boxes, _ = loop
    x, y, _, _ = boxes.panel

    assert not animator.press_clouds(x - 50, y)  # the chart
    assert not animator.release_clouds()
    assert animator.press_clouds(x + 50, y + 50)
    assert animator.release_clouds()
    assert not animator.release_clouds()


def test_play_button_toggles_and_another_day_starts_afresh(loop, view_model) -> None:
    animator, boxes, _ = loop
    x, y, width, height = boxes.play
    middle = (x + width / 2, y + height / 2)

    animator.press_clouds(*middle)
    assert animator.state().clouds.playing
    animator.show(replace(view_model, selected_day=1))
    assert not animator.state().clouds.playing
    assert animator.state().clouds.position is None
