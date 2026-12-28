"""Wind-direction helpers."""

_COMPASS_POINTS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                   "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")  # fmt: skip

_SECTOR_DEGREES = 360 / len(_COMPASS_POINTS)


def degrees_to_compass(degrees: float) -> str:
    """Map a bearing to the nearest of 16 compass points (meteorological convention:
    the direction the wind blows *from*)."""
    # Shift by half a sector so each point is centred on its bearing (N covers 348.75°–11.25°).
    index = int(((degrees % 360) + _SECTOR_DEGREES / 2) // _SECTOR_DEGREES) % len(_COMPASS_POINTS)
    return _COMPASS_POINTS[index]
