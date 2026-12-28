"""Shared HTTP plumbing.

All network access goes through one ``httpx.Client`` created here and injected into the
clients, so tests can intercept it (``respx``) and future concerns such as caching or
retries have a single place to live.
"""

from collections.abc import Mapping
from typing import Any

import httpx

from desk_rain import __version__
from desk_rain.core.errors import ServiceUnavailableError

DEFAULT_TIMEOUT_SECONDS = 5.0


def create_http_client(timeout: float = DEFAULT_TIMEOUT_SECONDS) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        headers={"User-Agent": f"desk-rain/{__version__}"},
    )


def get_json(
    client: httpx.Client, url: str, params: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """GET ``url`` and return its JSON object body.

    Raises:
        ServiceUnavailableError: on network failure, timeout, HTTP error status, or a body
            that is not a JSON object. The message is suitable to show the user.
    """
    host = httpx.URL(url).host
    try:
        response = client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise ServiceUnavailableError(f"{host} did not respond in time.") from exc
    except httpx.TransportError as exc:
        raise ServiceUnavailableError(
            f"Could not reach {host}. Check your internet connection."
        ) from exc

    if response.is_error:
        raise ServiceUnavailableError(
            f"{host} returned HTTP {response.status_code}{_error_reason(response)}."
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise ServiceUnavailableError(f"{host} returned a response that is not JSON.") from exc
    if not isinstance(payload, dict):
        raise ServiceUnavailableError(f"{host} returned an unexpected response.")
    return payload


def _error_reason(response: httpx.Response) -> str:
    """Open-Meteo reports errors as ``{"error": true, "reason": "..."}``; surface the reason."""
    try:
        reason = response.json().get("reason")
    except ValueError, AttributeError:
        return ""
    return f": {reason}" if isinstance(reason, str) and reason else ""
