"""Where everything in the detail window goes, as a pure function of the window size.

The window is painted, like the card, so this one layout is shared by the painter (where to
draw), the animation loop (what the pointer is over) and click handling (which day was hit).
"""

from dataclasses import dataclass
from enum import StrEnum

type Box = tuple[float, float, float, float]  # x, y, width, height

MARGIN = 24.0
GAP = 12.0
HEADER_TOP, HEADER_HEIGHT = 16.0, 36.0  # the place picker and the "updated" line
HERO_HEIGHT = 118.0
DAY_ROW_HEIGHT = 104.0
TILE_HEIGHT = 108.0
TILE_COLUMNS = 5
FOOTER_HEIGHT = 18.0
MIN_CHART_HEIGHT = 130.0
PICKER_WIDTH = 360.0  # at most; the place button is as wide as the place's name
CONTROL_WIDTH, CONTROL_HEIGHT = 46.0, 32.0  # minimise, maximise and close, top right
CONTROL_COUNT = 3
CLOUDS_SHARE = 0.36  # of the chart's row; the hour labels need the rest
PLAY_SIZE, TRACK_HEIGHT = 28.0, 10.0
RESIZE_BORDER = 6.0  # the window is borderless: this close to an edge, a drag resizes


class Edge(StrEnum):
    LEFT = "left"
    TOP = "top"
    RIGHT = "right"
    BOTTOM = "bottom"


@dataclass(frozen=True, slots=True)
class CloudBoxes:
    """The cloud panel, beside the chart. A press on ``play`` plays; anywhere else, scrubs."""

    panel: Box
    play: Box
    track: Box  # the timeline, along the bottom


@dataclass(frozen=True, slots=True)
class DetailLayout:
    header: Box  # the row the place picker sits in, clear of the window controls
    picker: Box
    controls: Box  # minimise, maximise and close, flush with the top right corner
    drag: Box  # open sky at the top: dragging here moves the window
    hero: Box  # big temperature and conditions, over open sky
    days: tuple[Box, ...]
    chart_panel: Box
    clouds: CloudBoxes
    tiles: tuple[Box, ...]
    footer: Box


def minimum_height(tile_count: int) -> float:
    """Pure: the shortest window that fits everything with the smallest chart."""
    return _content_height(tile_count, MIN_CHART_HEIGHT)


def detail_layout(width: float, height: float, day_count: int, tile_count: int) -> DetailLayout:
    """Pure: the layout for a window of ``width`` x ``height``. The chart takes whatever height
    is left over, but never less than ``MIN_CHART_HEIGHT``."""
    inner = width - 2 * MARGIN
    controls_width = CONTROL_COUNT * CONTROL_WIDTH
    controls = (width - controls_width, 0.0, controls_width, CONTROL_HEIGHT)
    header = (MARGIN, HEADER_TOP, inner - controls_width, HEADER_HEIGHT)
    picker = (MARGIN, HEADER_TOP, min(PICKER_WIDTH, inner), HEADER_HEIGHT)
    hero_top = HEADER_TOP + HEADER_HEIGHT + 6
    hero = (MARGIN, hero_top, inner, HERO_HEIGHT)

    days_top = hero_top + HERO_HEIGHT + GAP
    days = _row(MARGIN, days_top, inner, DAY_ROW_HEIGHT, day_count, 10.0)

    rows = -(-tile_count // TILE_COLUMNS)  # ceiling division
    tiles_height = rows * TILE_HEIGHT + max(0, rows - 1) * GAP
    footer_top = height - MARGIN / 2 - FOOTER_HEIGHT
    tiles_top = footer_top - GAP - tiles_height
    chart_top = days_top + DAY_ROW_HEIGHT + GAP
    chart_height = max(MIN_CHART_HEIGHT, tiles_top - GAP - chart_top)
    tiles_top = chart_top + chart_height + GAP  # moves down only if the window is too short

    clouds_width = round((inner - GAP) * CLOUDS_SHARE)
    chart_width = inner - GAP - clouds_width
    clouds_box = (MARGIN + chart_width + GAP, chart_top, clouds_width, chart_height)

    tiles = tuple(
        box
        for row in range(rows)
        for box in _row(
            MARGIN,
            tiles_top + row * (TILE_HEIGHT + GAP),
            inner,
            TILE_HEIGHT,
            TILE_COLUMNS,
            GAP,
        )
    )[:tile_count]
    return DetailLayout(
        header=header,
        picker=picker,
        controls=controls,
        drag=(0.0, 0.0, width, days_top - GAP / 2),
        hero=hero,
        days=days,
        chart_panel=(MARGIN, chart_top, chart_width, chart_height),
        clouds=_cloud_boxes(clouds_box),
        tiles=tiles,
        footer=(MARGIN, tiles_top + tiles_height + GAP, inner, FOOTER_HEIGHT),
    )


def box_at(boxes: tuple[Box, ...], x: float, y: float) -> int | None:
    """Pure: the index of the box containing (x, y), if any."""
    return next(
        (
            index
            for index, (left, top, width, height) in enumerate(boxes)
            if left <= x < left + width and top <= y < top + height
        ),
        None,
    )


def edges_at(x: float, y: float, width: float, height: float) -> frozenset[Edge]:
    """Pure: the window edges within ``RESIZE_BORDER`` of (x, y): one for a side, two for a
    corner, none inside."""
    near = {
        Edge.LEFT: x < RESIZE_BORDER,
        Edge.TOP: y < RESIZE_BORDER,
        Edge.RIGHT: x >= width - RESIZE_BORDER,
        Edge.BOTTOM: y >= height - RESIZE_BORDER,
    }
    return frozenset(edge for edge, is_near in near.items() if is_near)


def _cloud_boxes(panel: Box) -> CloudBoxes:
    left, top, width, height = panel
    play_top = top + height - PLAY_SIZE - 12
    track_left = left + 14 + PLAY_SIZE + 12
    return CloudBoxes(
        panel=panel,
        play=(left + 14, play_top, PLAY_SIZE, PLAY_SIZE),
        track=(
            track_left,
            play_top + (PLAY_SIZE - TRACK_HEIGHT) / 2 + 4,  # room for the layers' line above
            left + width - 16 - track_left,
            TRACK_HEIGHT,
        ),
    )


def _row(left: float, top: float, width: float, height: float, count: int, gap: float):
    if count <= 0:
        return ()
    cell = (width - gap * (count - 1)) / count
    return tuple((left + index * (cell + gap), top, cell, height) for index in range(count))


def _content_height(tile_count: int, chart_height: float) -> float:
    rows = -(-tile_count // TILE_COLUMNS)
    return (
        HEADER_TOP
        + HEADER_HEIGHT
        + 6
        + HERO_HEIGHT
        + GAP
        + DAY_ROW_HEIGHT
        + GAP
        + chart_height
        + GAP
        + rows * TILE_HEIGHT
        + max(0, rows - 1) * GAP
        + GAP
        + FOOTER_HEIGHT
        + MARGIN / 2
    )
