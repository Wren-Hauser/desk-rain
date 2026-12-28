"""Place-name search via the Open-Meteo Geocoding API."""

from typing import Any

from desk_rain.core.errors import LocationNotFoundError, ServiceUnavailableError
from desk_rain.core.http import FetchJson
from desk_rain.core.models import Location, make_location

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


def search_place(fetch_json: FetchJson, place_name: str) -> Location:
    """Return the best match for ``place_name``.

    Raises:
        LocationNotFoundError: nothing matched.
        ServiceUnavailableError: the API failed or returned malformed data.
    """
    payload = fetch_json(GEOCODING_URL, {"name": place_name, "count": 1})
    return parse_geocoding_response(payload, place_name)


def parse_geocoding_response(payload: dict[str, Any], place_name: str) -> Location:
    """Pure: turn a geocoding response into the best-matching ``Location``."""
    # The API omits "results" entirely (rather than returning []) when nothing matches.
    results = payload.get("results") or []
    if not results:
        raise LocationNotFoundError(f"No place found matching {place_name!r}.")

    best_match = results[0]
    try:
        return make_location(
            float(best_match["latitude"]),
            float(best_match["longitude"]),
            city=best_match.get("name"),
            region=best_match.get("admin1"),
            country=best_match.get("country_code"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError("Geocoding API returned an unexpected result.") from exc
