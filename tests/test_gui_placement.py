import pytest

from desk_rain.gui.placement import (
    MARGIN,
    default_position,
    read_geometry,
    read_position,
    restore_position,
    snap_to_edges,
    write_geometry,
    write_position,
)

SCREEN = (0, 0, 1920, 1040)  # usable area above a 40 px taskbar
SECOND = (1920, 0, 1280, 1024)
SIZE = (320, 220)


def test_default_is_the_bottom_right_corner() -> None:
    assert default_position(SCREEN, SIZE) == (1920 - 320 - MARGIN, 1040 - 220 - MARGIN)


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        ((5, 7), (MARGIN, MARGIN)),  # top-left corner
        ((1590, 810), (1920 - 320 - MARGIN, 1040 - 220 - MARGIN)),  # bottom-right
        ((800, 3), (800, MARGIN)),  # top edge only
        ((800, 400), (800, 400)),  # middle of the screen: left alone
    ],
)
def test_snaps_to_nearby_edges(position, expected) -> None:
    assert snap_to_edges(position, SIZE, SCREEN) == expected


def test_snapping_uses_the_screens_own_coordinates() -> None:
    assert snap_to_edges((1925, 5), SIZE, SECOND) == (1920 + MARGIN, MARGIN)


@pytest.mark.parametrize(
    ("saved", "screens", "expected"),
    [
        ((100, 100), (SCREEN,), (100, 100)),
        ((2000, 100), (SCREEN, SECOND), (2000, 100)),  # on the second monitor
        ((2000, 100), (SCREEN,), default_position(SCREEN, SIZE)),  # monitor unplugged
        (None, (SCREEN,), default_position(SCREEN, SIZE)),
    ],
)
def test_restore_position(saved, screens, expected) -> None:
    assert restore_position(saved, SIZE, screens) == expected


def test_position_round_trips_and_bad_files_are_ignored(tmp_path) -> None:
    path = tmp_path / "state" / "window.json"
    assert read_position(path) is None

    write_position(path, (12, -40))
    assert read_position(path) == (12, -40)

    path.write_text("{not json", encoding="utf-8")
    assert read_position(path) is None


def test_geometry_round_trips_and_bad_files_are_ignored(tmp_path) -> None:
    path = tmp_path / "state" / "details.json"
    assert read_geometry(path) is None

    write_geometry(path, b"\x01\xd9\xd0\xcb geometry")
    assert read_geometry(path) == b"\x01\xd9\xd0\xcb geometry"

    for broken in ("{not json", '{"geometry": "not base64!"}', '{"other": 1}', "[]"):
        path.write_text(broken, encoding="utf-8")
        assert read_geometry(path) is None
