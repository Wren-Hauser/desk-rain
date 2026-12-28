"""Where the card sits on screen: the default corner, snapping to edges, and checking that a
saved position is still on a screen. Pure arithmetic on plain tuples; no Qt.

Also stores the detail window's geometry: Qt's own ``saveGeometry()`` bytes, kept as they are
(they hold size, position and maximised state, and Qt checks them against the screens when
restoring)."""

import base64
import binascii
import json
import logging
from pathlib import Path

type Point = tuple[int, int]
type Size = tuple[int, int]
type Rect = tuple[int, int, int, int]  # x, y, width, height

logger = logging.getLogger(__name__)

MARGIN = 16  # gap kept between the card and the screen edge
SNAP_DISTANCE = 32  # closer than this to an edge and the card snaps to it


def default_position(available: Rect, size: Size) -> Point:
    """Bottom-right corner of the screen's usable area (above the taskbar)."""
    x, y, width, height = available
    return x + width - size[0] - MARGIN, y + height - size[1] - MARGIN


def snap_to_edges(position: Point, size: Size, available: Rect) -> Point:
    """Pull the card to ``MARGIN`` from any edge it's within ``SNAP_DISTANCE`` of, so it settles
    neatly into a corner or along a side."""
    x, y = position
    left, top, width, height = available
    right, bottom = left + width - size[0], top + height - size[1]

    def snap(value: int, low: int, high: int) -> int:
        if abs(value - low) <= SNAP_DISTANCE + MARGIN:
            return low + MARGIN
        if abs(value - high) <= SNAP_DISTANCE + MARGIN:
            return high - MARGIN
        return value

    return snap(x, left, right), snap(y, top, bottom)


def restore_position(saved: Point | None, size: Size, screens: tuple[Rect, ...]) -> Point:
    """The saved position if the card would still be mostly visible there (a monitor may have
    been unplugged since); otherwise the default corner of the first screen."""
    if saved is not None:
        centre = (saved[0] + size[0] // 2, saved[1] + size[1] // 2)
        if any(_contains(screen, centre) for screen in screens):
            return saved
    return default_position(screens[0], size)


def _contains(rect: Rect, point: Point) -> bool:
    x, y, width, height = rect
    return x <= point[0] < x + width and y <= point[1] < y + height


# --- Persistence: one small JSON file. Failures are logged, never raised: losing the window
# position isn't worth an error message.


def read_position(path: Path) -> Point | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return int(data["x"]), int(data["y"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("ignoring unreadable window position %s: %s", path, exc)
        return None


def write_position(path: Path, position: Point) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"x": position[0], "y": position[1]}), encoding="utf-8")
    except OSError as exc:
        logger.warning("could not save window position to %s: %s", path, exc)


def read_geometry(path: Path) -> bytes | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return base64.b64decode(data["geometry"], validate=True)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, binascii.Error) as exc:
        logger.warning("ignoring unreadable window geometry %s: %s", path, exc)
        return None


def write_geometry(path: Path, geometry: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        encoded = base64.b64encode(geometry).decode("ascii")
        path.write_text(json.dumps({"geometry": encoded}), encoding="utf-8")
    except OSError as exc:
        logger.warning("could not save window geometry to %s: %s", path, exc)
