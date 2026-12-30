"""The detail window's pure parts: layout, place choices and animation timing."""

import itertools
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt

from desk_rain.core.models import ForecastQuery, Units, WeatherReport, make_location
from desk_rain.core.weather_client import parse_forecast
from desk_rain.gui import scene
from desk_rain.gui.detail_animation import (
    CALM_FRAME_MS,
    CROSS_FADE_FRAME_MS,
    CROSS_FADE_SECONDS,
    FAST_FRAME_MS,
    cross_fade_progress,
    pointer_cursor,
    wants_cross_fade,
    window_frame_interval,
)
from desk_rain.gui.detail_layout import (
    CONTROL_HEIGHT,
    MARGIN,
    MIN_CHART_HEIGHT,
    RESIZE_BORDER,
    TILE_COLUMNS,
    Edge,
    box_at,
    detail_layout,
    edges_at,
    minimum_height,
)
from desk_rain.gui.detail_view_model import to_detail_view_model
from desk_rain.gui.places import PlaceAction, place_choices
from desk_rain.gui.scene import DayPhase, Precipitation, SceneSpec
from desk_rain.gui.view_model import ViewState

PARIS = make_location(48.85, 2.35, city="Paris", country="FR")
OSLO = make_location(59.91, 10.75, city="Oslo", country="NO")
HOME = make_location(39.74, -104.99, city="Denver", country="US")


# --- Layout ----------------------------------------------------------------------------------


def _bottom(box) -> float:
    return box[1] + box[3]


@pytest.mark.parametrize("size", [(900, 716), (1100, 900), (1920, 1200)])
def test_layout_stacks_top_to_bottom_inside_the_window(size) -> None:
    width, height = size
    layout = detail_layout(width, height, day_count=7, tile_count=10)

    stack = [layout.header, layout.hero, layout.days[0], layout.chart_panel, layout.tiles[0]]
    assert all(_bottom(upper) <= lower[1] for upper, lower in itertools.pairwise(stack))
    assert _bottom(layout.tiles[-1]) <= layout.footer[1] <= _bottom(layout.footer) <= height
    assert all(box[0] >= MARGIN and box[0] + box[2] <= width - MARGIN + 0.01 for box in layout.days)
    assert layout.chart_panel[3] >= MIN_CHART_HEIGHT


def test_extra_height_goes_to_the_chart() -> None:
    short = detail_layout(1100, 800, 7, 10)
    tall = detail_layout(1100, 1000, 7, 10)

    assert tall.chart_panel[3] - short.chart_panel[3] == pytest.approx(200)
    assert tall.days == short.days  # everything above the chart stays put


@pytest.mark.parametrize("size", [(900, 716), (1100, 900), (1920, 1200)])
def test_the_cloud_panel_sits_beside_the_chart(size) -> None:
    layout = detail_layout(*size, 7, 10)
    x, y, width, height = layout.clouds.panel
    chart_x, chart_y, chart_width, chart_height = layout.chart_panel

    assert (y, height) == (chart_y, chart_height)
    assert chart_x + chart_width < x and x + width == pytest.approx(size[0] - MARGIN)
    for box in (layout.clouds.play, layout.clouds.track):
        assert x < box[0] and box[0] + box[2] < x + width
        assert y < box[1] and _bottom(box) < y + height
    assert layout.clouds.play[0] + layout.clouds.play[2] < layout.clouds.track[0]


def test_tiles_wrap_into_rows_of_five() -> None:
    layout = detail_layout(1100, 900, 7, 10)

    rows = sorted({box[1] for box in layout.tiles})
    assert len(rows) == 10 // TILE_COLUMNS
    assert minimum_height(10) < minimum_height(15)


def test_controls_sit_in_the_top_right_corner_clear_of_the_header() -> None:
    layout = detail_layout(1100, 900, 7, 10)
    x, y, width, height = layout.controls

    assert (x + width, y, height) == (1100, 0, CONTROL_HEIGHT)
    assert layout.header[0] + layout.header[2] < x
    # The sky above the days moves the window; the days themselves don't.
    assert box_at((layout.drag,), 500, layout.hero[1] + 10) == 0
    assert box_at((layout.drag,), 500, layout.days[0][1] + 10) is None


def test_edges_near_the_border_resize() -> None:
    inside = RESIZE_BORDER + 1
    assert edges_at(500, 400, 1100, 900) == frozenset()
    assert edges_at(1, 400, 1100, 900) == {Edge.LEFT}
    assert edges_at(1099, 899, 1100, 900) == {Edge.RIGHT, Edge.BOTTOM}
    assert edges_at(inside, inside, 1100, 900) == frozenset()


def test_box_at_finds_the_box_under_a_point() -> None:
    boxes = ((0, 0, 10, 10), (20, 0, 10, 10))

    assert [box_at(boxes, x, 5) for x in (5, 15, 25, 35)] == [0, None, 1, None]


# --- Place choices ---------------------------------------------------------------------------


def _labels(choices) -> list[str | None]:
    return [choice.label for choice in choices]


def test_default_location_is_named_once_known() -> None:
    choices, current = place_choices((), None, HOME)

    assert _labels(choices) == ["My location · Denver, US", None, "Search for a place…"]
    assert current == 0
    assert place_choices((), None, None)[0][0].label == "My location"


def test_a_saved_place_offers_removal() -> None:
    choices, current = place_choices((PARIS, OSLO), OSLO, None)

    assert _labels(choices)[current] == "Oslo, NO"
    assert choices[-1].label == "Remove Oslo, NO from places"
    assert choices[-1].action is PlaceAction.REMOVE


def test_an_unsaved_place_is_listed_and_offers_saving() -> None:
    choices, current = place_choices((PARIS,), OSLO, None)

    assert _labels(choices) == [
        "My location",
        "Paris, FR",
        "Oslo, NO",
        None,
        "Search for a place…",
        "Save Oslo, NO to places",
    ]
    assert (current, choices[current].place) == (2, OSLO)
    assert choices[-1].action is PlaceAction.SAVE


# --- Animation timing ------------------------------------------------------------------------

CLEAR = SceneSpec(DayPhase.DAY, 0, Precipitation.NONE, 0, 0)
RAIN = SceneSpec(DayPhase.DAY, 0.9, Precipitation.RAIN, 1, 0.5)


def test_cross_fade_eases_from_zero_to_one() -> None:
    steps = [cross_fade_progress(10, 10 + CROSS_FADE_SECONDS * f) for f in (-1, 0, 0.5, 1, 2)]

    assert steps == [0, 0, pytest.approx(0.5), 1, 1]


def test_only_a_new_day_or_place_cross_fades(load_fixture) -> None:
    forecast = parse_forecast(
        load_fixture("forecast_detail_imperial.json"),
        ForecastQuery(Units.IMPERIAL, daily_days=2, hourly_days=2),
    )
    state = ViewState(report=WeatherReport(HOME, forecast))
    today = to_detail_view_model(state, None)
    tomorrow = to_detail_view_model(state, forecast.daily[1].day)
    refreshed = replace(today, status="Updated just now", busy=True)
    elsewhere = replace(today, location="Paris, FR")

    assert wants_cross_fade(today, tomorrow)
    assert not wants_cross_fade(today, refreshed)
    assert wants_cross_fade(today, elsewhere)
    assert not wants_cross_fade(None, today)


def test_frame_rate_follows_the_weather_and_fades() -> None:
    assert window_frame_interval(CLEAR, fading=True) == CROSS_FADE_FRAME_MS
    assert window_frame_interval(RAIN, fading=False) == FAST_FRAME_MS
    assert window_frame_interval(CLEAR, fading=False) == CALM_FRAME_MS
    assert window_frame_interval(CLEAR, fading=False, moving_clouds=True) < FAST_FRAME_MS


@pytest.mark.parametrize(
    ("edges", "over_day", "expected"),
    [
        (frozenset(), False, Qt.CursorShape.ArrowCursor),
        (frozenset(), True, Qt.CursorShape.PointingHandCursor),
        (frozenset({Edge.LEFT}), True, Qt.CursorShape.SizeHorCursor),
        (frozenset({Edge.BOTTOM}), False, Qt.CursorShape.SizeVerCursor),
        (frozenset({Edge.RIGHT, Edge.BOTTOM}), False, Qt.CursorShape.SizeFDiagCursor),
        (frozenset({Edge.RIGHT, Edge.TOP}), False, Qt.CursorShape.SizeBDiagCursor),
    ],
)
def test_pointer_cursor(edges, over_day, expected) -> None:
    assert pointer_cursor(edges, over_day) == expected


# --- Density ---------------------------------------------------------------------------------


def test_bigger_skies_get_more_particles_up_to_a_cap() -> None:
    card = len(scene.streaks(RAIN, 1.0, 320, 220))
    window = len(scene.streaks(RAIN, 1.0, 1100, 900))
    huge = len(scene.streaks(RAIN, 1.0, 4000, 3000))

    assert scene.density(320, 220) == scene.density(100, 100) == 1
    assert card < window <= huge
    assert huge == round(scene.particle_count(RAIN) * scene.MAX_DENSITY)
