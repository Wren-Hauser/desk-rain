"""Retry decorator for ``FetchJson`` functions."""

import logging
import time
from collections.abc import Callable

from desk_rain.core.errors import TransientServiceError
from desk_rain.core.http import FetchJson, QueryParams

logger = logging.getLogger(__name__)

DEFAULT_ATTEMPTS = 3
DEFAULT_BASE_DELAY_SECONDS = 0.5


def with_retry(
    fetch_json: FetchJson,
    *,
    attempts: int = DEFAULT_ATTEMPTS,
    base_delay_seconds: float | None = None,
    sleep: Callable[[float], None] | None = None,
) -> FetchJson:
    """Retry ``TransientServiceError`` with exponential backoff (0.5 s, 1 s, ... by default);
    other errors propagate immediately.

    ``base_delay_seconds`` and ``sleep`` default to values looked up at call time, so tests can
    patch ``DEFAULT_BASE_DELAY_SECONDS`` or pass ``sleep`` to avoid waiting.
    """
    if attempts < 1:
        raise ValueError("attempts must be at least 1")

    def fetch_with_retry(url: str, params: QueryParams = None):
        base_delay = (
            DEFAULT_BASE_DELAY_SECONDS if base_delay_seconds is None else base_delay_seconds
        )
        for attempt in range(1, attempts):
            try:
                return fetch_json(url, params)
            except TransientServiceError as exc:
                delay = base_delay * 2 ** (attempt - 1)
                logger.debug("attempt %d failed (%s); retrying in %.1fs", attempt, exc, delay)
                (sleep or time.sleep)(delay)
        return fetch_json(url, params)  # final attempt: let any error propagate

    return fetch_with_retry
