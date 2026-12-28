"""Ways of finding out where the user is.

A location source is any zero-argument function returning a ``Location``. Sources are built
with ``functools.partial`` so new ones (saved location, Windows Location API) are just new
functions; callers never care where the coordinates came from.
"""

from collections.abc import Callable
from functools import partial
from typing import Any

import httpx

from desk_rain.core.errors import LocationError, ServiceUnavailableError
from desk_rain.core.geocoding import search_place
from desk_rain.core.http import get_json
from desk_rain.core.models import Location, make_location

IPINFO_URL = "https://ipinfo.io/json"

type LocationSource = Callable[[], Location]


def locate_by_ip(http_client: httpx.Client) -> Location:
    """Approximate (city-level) location from the public IP address, via ipinfo.io.

    Raises:
        LocationError: the lookup failed or returned no usable coordinates.
    """
    try:
        payload = get_json(http_client, IPINFO_URL)
    except ServiceUnavailableError as exc:
        raise LocationError(f"Could not detect your location ({exc}) Try --city.") from exc
    return parse_ipinfo_response(payload)


def parse_ipinfo_response(payload: dict[str, Any]) -> Location:
    """Pure: turn an ipinfo.io response into a ``Location``."""
    # "loc" is "lat,lon". It's absent for private/reserved ("bogon") addresses.
    loc = payload.get("loc")
    if not isinstance(loc, str):
        raise LocationError("Could not detect your location from your IP. Try --city.")
    try:
        latitude_text, longitude_text = loc.split(",")
        return make_location(
            float(latitude_text),
            float(longitude_text),
            city=payload.get("city") or None,
            region=payload.get("region") or None,
            country=payload.get("country") or None,
        )
    except ValueError as exc:
        raise LocationError(f"ipinfo.io returned an unreadable location: {loc!r}.") from exc


def resolve_location_source(
    http_client: httpx.Client,
    *,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> LocationSource:
    """Pick a source by precedence: explicit coordinates > city name > IP lookup.

    Nothing is fetched here; the returned function performs the lookup when called.
    """
    if (latitude is None) != (longitude is None):
        raise ValueError("latitude and longitude must be given together")
    if latitude is not None and longitude is not None:
        fixed_location = make_location(latitude, longitude)  # validate eagerly
        return lambda: fixed_location
    if city:
        return partial(search_place, http_client, city)
    return partial(locate_by_ip, http_client)
