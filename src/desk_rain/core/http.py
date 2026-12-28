"""Shared HTTP plumbing.

Everything above this module fetches JSON through a ``FetchJson`` function rather than an
``httpx.Client``. That lets cross-cutting behaviour (retries, caching, logging) be layered on
by wrapping the function, without the API modules knowing about it (see ``core/wiring.py``).
"""

import logging
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from desk_rain import __version__
from desk_rain.core.errors import ServiceUnavailableError, TransientServiceError

DEFAULT_TIMEOUT_SECONDS = 5.0

type QueryParams = Mapping[str, Any] | None
type FetchJson = Callable[[str, QueryParams], dict[str, Any]]

logger = logging.getLogger(__name__)


def create_http_client(timeout: float = DEFAULT_TIMEOUT_SECONDS) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        headers={"User-Agent": f"desk-rain/{__version__}"},
    )


def get_json(client: httpx.Client, url: str, params: QueryParams = None) -> dict[str, Any]:
    """GET ``url`` and return its JSON object body. Bind ``client`` with ``partial`` to get a
    ``FetchJson``.

    Raises:
        TransientServiceError: timeout, connection failure or HTTP 5xx (worth retrying).
        ServiceUnavailableError: any other HTTP error status, or a body that is not a JSON
            object. Messages are suitable to show the user.
    """
    host = httpx.URL(url).host
    logger.debug("GET %s params=%s", url, dict(params or {}))
    try:
        response = client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise TransientServiceError(f"{host} did not respond in time.") from exc
    except httpx.TransportError as exc:
        raise TransientServiceError(
            f"Could not reach {host}. Check your internet connection."
        ) from exc

    logger.debug("%s -> HTTP %d", host, response.status_code)
    if response.is_error:
        message = f"{host} returned HTTP {response.status_code}{_error_reason(response)}."
        if response.is_server_error:
            raise TransientServiceError(message)
        # 4xx (including 429: ipinfo's limits are monthly, so retrying won't help).
        raise ServiceUnavailableError(message)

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
