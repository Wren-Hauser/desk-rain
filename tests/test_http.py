import httpx
import pytest
from respx.models import AllMockedAssertionError

from desk_rain.core.errors import ServiceUnavailableError, TransientServiceError

URL = "https://api.example.test/data"


def test_returns_json_object(mock_api, fetch_json) -> None:
    mock_api.get(URL).respond(json={"ok": True})
    assert fetch_json(URL, None) == {"ok": True}


def test_sends_query_params(mock_api, fetch_json) -> None:
    route = mock_api.get(URL).respond(json={})
    fetch_json(URL, {"a": 1})
    assert route.calls.last.request.url.params["a"] == "1"


@pytest.mark.parametrize(
    "side_effect",
    [httpx.ReadTimeout("slow"), httpx.ConnectError("down")],
    ids=["timeout", "connection"],
)
def test_network_failures_are_transient(mock_api, fetch_json, side_effect) -> None:
    mock_api.get(URL).mock(side_effect=side_effect)
    with pytest.raises(TransientServiceError):
        fetch_json(URL, None)


def test_server_errors_are_transient(mock_api, fetch_json) -> None:
    mock_api.get(URL).respond(status_code=503)
    with pytest.raises(TransientServiceError, match="HTTP 503"):
        fetch_json(URL, None)


@pytest.mark.parametrize("status", [400, 404, 429])
def test_client_errors_are_not_transient(mock_api, fetch_json, status: int) -> None:
    mock_api.get(URL).respond(status_code=status)
    with pytest.raises(ServiceUnavailableError) as error:
        fetch_json(URL, None)
    assert not isinstance(error.value, TransientServiceError)


def test_api_error_reason_is_surfaced(mock_api, fetch_json) -> None:
    mock_api.get(URL).respond(status_code=400, json={"error": True, "reason": "Bad latitude"})
    with pytest.raises(ServiceUnavailableError, match="HTTP 400: Bad latitude"):
        fetch_json(URL, None)


@pytest.mark.parametrize(
    ("body", "message"), [("<html>", "not JSON"), ("[1, 2]", "unexpected response")]
)
def test_unusable_bodies_are_reported(mock_api, fetch_json, body: str, message: str) -> None:
    mock_api.get(URL).respond(text=body)
    with pytest.raises(ServiceUnavailableError, match=message):
        fetch_json(URL, None)


def test_unmocked_requests_never_reach_the_network(mock_api, http_client) -> None:
    with pytest.raises(AllMockedAssertionError):
        http_client.get("https://example.com")
