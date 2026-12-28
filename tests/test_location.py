import httpx
import pytest
from respx.models import AllMockedAssertionError

from desk_rain.core.errors import LocationError, LocationNotFoundError, ServiceUnavailableError
from desk_rain.core.geocoding import GEOCODING_URL, parse_geocoding_response, search_place
from desk_rain.core.location import (
    IPINFO_URL,
    locate_by_ip,
    parse_ipinfo_response,
    resolve_location_source,
)
from desk_rain.core.models import Location, location_display_name, make_location

# --- Location data and pure helpers ---------------------------------------------------------


def test_display_name_joins_known_parts() -> None:
    location = make_location(39.74, -104.99, city="Denver", region="Colorado", country="US")
    assert location_display_name(location) == "Denver, Colorado, US"


def test_display_name_skips_region_that_repeats_city() -> None:
    location = make_location(35.69, 139.69, city="Tokyo", region="Tokyo", country="JP")
    assert location_display_name(location) == "Tokyo, JP"


def test_display_name_falls_back_to_coordinates() -> None:
    assert location_display_name(make_location(51.5, -0.12)) == "51.5000, -0.1200"


@pytest.mark.parametrize(("lat", "lon"), [(90.1, 0), (-90.1, 0), (0, 180.1), (0, -180.1)])
def test_make_location_rejects_out_of_range_coordinates(lat: float, lon: float) -> None:
    with pytest.raises(ValueError):
        make_location(lat, lon)


# --- IP lookup ------------------------------------------------------------------------------


def test_parse_ipinfo_response(load_fixture) -> None:
    location = parse_ipinfo_response(load_fixture("ipinfo_denver.json"))
    assert location == Location(39.7392, -104.9903, city="Denver", region="Colorado", country="US")


def test_parse_ipinfo_bogon_address(load_fixture) -> None:
    with pytest.raises(LocationError, match="--city"):
        parse_ipinfo_response(load_fixture("ipinfo_bogon.json"))


def test_parse_ipinfo_malformed_loc() -> None:
    with pytest.raises(LocationError, match="unreadable"):
        parse_ipinfo_response({"loc": "not-a-coordinate"})


def test_locate_by_ip_fetches_and_parses(mock_api, http_client, load_fixture) -> None:
    mock_api.get(IPINFO_URL).respond(json=load_fixture("ipinfo_denver.json"))
    assert locate_by_ip(http_client).city == "Denver"


def test_locate_by_ip_rate_limit_suggests_city(mock_api, http_client) -> None:
    mock_api.get(IPINFO_URL).respond(status_code=429)

    with pytest.raises(LocationError, match=r"HTTP 429.*--city"):
        locate_by_ip(http_client)


def test_locate_by_ip_network_failure_is_a_location_error(mock_api, http_client) -> None:
    mock_api.get(IPINFO_URL).mock(side_effect=httpx.ConnectError("boom"))

    with pytest.raises(LocationError, match="internet connection"):
        locate_by_ip(http_client)


# --- Geocoding ------------------------------------------------------------------------------


def test_parse_geocoding_best_match(load_fixture) -> None:
    location = parse_geocoding_response(load_fixture("geocoding_london.json"), "London")
    assert location == Location(51.50853, -0.12574, city="London", region="England", country="GB")


def test_parse_geocoding_no_results_raises_not_found(load_fixture) -> None:
    with pytest.raises(LocationNotFoundError, match="Atlantis"):
        parse_geocoding_response(load_fixture("geocoding_no_results.json"), "Atlantis")


def test_parse_geocoding_malformed_result_is_service_error() -> None:
    with pytest.raises(ServiceUnavailableError):
        parse_geocoding_response({"results": [{"name": "Nowhere"}]}, "Nowhere")


def test_search_place_sends_query(mock_api, http_client, load_fixture) -> None:
    route = mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))

    search_place(http_client, "London")

    assert route.calls.last.request.url.params["name"] == "London"
    assert route.calls.last.request.url.params["count"] == "1"


# --- Source selection (nothing is fetched until the source is called) ----------------------


def test_coordinates_take_precedence_over_city(mock_api, http_client) -> None:
    locate = resolve_location_source(http_client, city="London", latitude=1.0, longitude=2.0)

    assert locate() == Location(1.0, 2.0)
    assert not mock_api.calls  # no lookup needed


def test_city_takes_precedence_over_ip(mock_api, http_client, load_fixture) -> None:
    geocoding = mock_api.get(GEOCODING_URL).respond(json=load_fixture("geocoding_london.json"))
    ipinfo = mock_api.get(IPINFO_URL)

    assert resolve_location_source(http_client, city="London")().city == "London"
    assert geocoding.called
    assert not ipinfo.called


def test_ip_is_the_default(mock_api, http_client, load_fixture) -> None:
    ipinfo = mock_api.get(IPINFO_URL).respond(json=load_fixture("ipinfo_denver.json"))

    assert resolve_location_source(http_client)().city == "Denver"
    assert ipinfo.called


def test_resolving_does_not_fetch(mock_api, http_client) -> None:
    resolve_location_source(http_client)
    resolve_location_source(http_client, city="London")
    assert not mock_api.calls


def test_half_a_coordinate_pair_is_rejected(http_client) -> None:
    with pytest.raises(ValueError):
        resolve_location_source(http_client, latitude=1.0)


def test_no_real_network_in_tests(mock_api, http_client) -> None:
    """Guard: an unmocked request must fail rather than reach the internet."""
    with pytest.raises(AllMockedAssertionError):
        http_client.get("https://example.com")
