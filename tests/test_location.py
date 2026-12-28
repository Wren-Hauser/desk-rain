import httpx
import pytest

from desk_rain.core.errors import LocationError, LocationNotFoundError, ServiceUnavailableError
from desk_rain.core.geocoding import (
    GEOCODING_URL,
    parse_geocoding_response,
    search_place,
    search_places,
)
from desk_rain.core.location import (
    IPINFO_URL,
    locate_by_ip,
    parse_ipinfo_response,
    resolve_location_source,
)
from desk_rain.core.models import Location, location_display_name, make_location

# --- Location data --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        ({"city": "Denver", "region": "Colorado", "country": "US"}, "Denver, Colorado, US"),
        ({"city": "Tokyo", "region": "Tokyo", "country": "JP"}, "Tokyo, JP"),  # no repeat
        ({}, "51.5000, -0.1200"),  # falls back to coordinates
    ],
)
def test_display_name(parts: dict, expected: str) -> None:
    assert location_display_name(make_location(51.5, -0.12, **parts)) == expected


@pytest.mark.parametrize(("lat", "lon"), [(90.1, 0), (-90.1, 0), (0, 180.1), (0, -180.1)])
def test_make_location_rejects_out_of_range_coordinates(lat: float, lon: float) -> None:
    with pytest.raises(ValueError):
        make_location(lat, lon)


# --- IP lookup ------------------------------------------------------------------------------


def test_parse_ipinfo_response(load_fixture) -> None:
    location = parse_ipinfo_response(load_fixture("ipinfo_denver.json"))
    assert location == Location(39.7392, -104.9903, city="Denver", region="Colorado", country="US")


@pytest.mark.parametrize(
    ("payload", "message"),
    [({"ip": "10.0.0.1", "bogon": True}, "--city"), ({"loc": "nonsense"}, "unreadable")],
    ids=["bogon", "malformed"],
)
def test_parse_ipinfo_without_usable_coordinates(payload: dict, message: str) -> None:
    with pytest.raises(LocationError, match=message):
        parse_ipinfo_response(payload)


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(429), r"HTTP 429.*--city"),
        (httpx.ConnectError("boom"), r"internet connection.*--city"),
    ],
    ids=["rate-limited", "offline"],
)
def test_ip_lookup_failures_become_location_errors(
    mock_api, fetch_json, response, message: str
) -> None:
    mock_api.get(IPINFO_URL).mock(side_effect=[response])

    with pytest.raises(LocationError, match=message):
        locate_by_ip(fetch_json)


# --- Geocoding ------------------------------------------------------------------------------


def test_search_places_returns_every_match(mock_api, fetch_json, load_fixture) -> None:
    payload = load_fixture("geocoding_london.json")
    payload["results"].append(payload["results"][0] | {"name": "London", "admin1": "Ontario",
                                                        "country_code": "CA"})  # fmt: skip
    route = mock_api.get(GEOCODING_URL).respond(json=payload)

    matches = search_places(fetch_json, "London", limit=5)

    assert [match.region for match in matches] == ["England", "Ontario"]
    assert route.calls.last.request.url.params["count"] == "5"


def test_search_place(mock_api, fetch_json, load_fixture) -> None:
    route = mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))

    location = search_place(fetch_json, "London")

    assert location == Location(51.50853, -0.12574, city="London", region="England", country="GB")
    assert route.calls.last.request.url.params["name"] == "London"
    assert route.calls.last.request.url.params["count"] == "1"


def test_parse_geocoding_no_results(load_fixture) -> None:
    with pytest.raises(LocationNotFoundError, match="Atlantis"):
        parse_geocoding_response(load_fixture("geocoding_no_results.json"), "Atlantis")


def test_parse_geocoding_malformed_result() -> None:
    with pytest.raises(ServiceUnavailableError):
        parse_geocoding_response({"results": [{"name": "Nowhere"}]}, "Nowhere")


# --- Source selection (nothing is fetched until the source is called) ----------------------


def test_coordinates_beat_city_and_need_no_lookup(mock_api, fetch_json) -> None:
    locate = resolve_location_source(fetch_json, city="London", latitude=1.0, longitude=2.0)

    assert locate() == Location(1.0, 2.0)
    assert not mock_api.calls


def test_city_beats_ip(mock_api, fetch_json, load_fixture) -> None:
    mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))
    ipinfo = mock_api.get(IPINFO_URL)

    locate = resolve_location_source(fetch_json, city="London")
    assert not mock_api.calls  # lazy

    assert locate().city == "London"
    assert not ipinfo.called


def test_ip_is_the_default(mock_api, fetch_json, load_fixture) -> None:
    mock_api.get(IPINFO_URL).respond(json=load_fixture("ipinfo_denver.json"))
    assert resolve_location_source(fetch_json)().city == "Denver"


def test_half_a_coordinate_pair_is_rejected(fetch_json) -> None:
    with pytest.raises(ValueError):
        resolve_location_source(fetch_json, latitude=1.0)
