"""Place-name search via the Open-Meteo Geocoding API."""

from typing import Any

from desk_rain.core.errors import LocationNotFoundError, ServiceUnavailableError
from desk_rain.core.http import FetchJson
from desk_rain.core.models import Location, make_location

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


def search_place(fetch_json: FetchJson, place_name: str) -> Location:
    """Return the best match for ``place_name``. Raises like ``search_places``."""
    return search_places(fetch_json, place_name, limit=1)[0]


def search_places(fetch_json: FetchJson, place_name: str, *, limit: int) -> tuple[Location, ...]:
    """Return up to ``limit`` matches, best first.

    Raises:
        LocationNotFoundError: nothing matched.
        ServiceUnavailableError: the API failed or returned malformed data.
    """
    payload = fetch_json(GEOCODING_URL, {"name": place_name, "count": limit})
    return parse_geocoding_response(payload, place_name)


def parse_geocoding_response(payload: dict[str, Any], place_name: str) -> tuple[Location, ...]:
    """Pure: turn a geocoding response into ``Location``s, best match first."""
    # The API omits "results" entirely (rather than returning []) when nothing matches.
    results = payload.get("results") or []
    if not results:
        raise LocationNotFoundError(f"No place found matching {place_name!r}.")
    try:
        return tuple(
            make_location(
                float(result["latitude"]),
                float(result["longitude"]),
                city=result.get("name"),
                region=result.get("admin1"),
                country=result.get("country_code"),
            )
            for result in results
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError("Geocoding API returned an unexpected result.") from exc
