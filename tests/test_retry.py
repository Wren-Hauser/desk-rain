import pytest

from desk_rain.core.errors import ServiceUnavailableError, TransientServiceError
from desk_rain.core.retry import with_retry


def _flaky(failures: list[Exception], result: dict | None = None):
    """A fake FetchJson that raises each queued error once, then returns ``result``."""
    calls: list[str] = []

    def fetch(url, params=None):
        calls.append(url)
        if failures:
            raise failures.pop(0)
        return result or {"ok": True}

    return fetch, calls


def test_succeeds_after_transient_failures() -> None:
    fetch, calls = _flaky([TransientServiceError("a"), TransientServiceError("b")])
    delays: list[float] = []

    result = with_retry(fetch, attempts=3, base_delay_seconds=0.5, sleep=delays.append)("u")

    assert result == {"ok": True}
    assert len(calls) == 3
    assert delays == [0.5, 1.0]  # exponential backoff


def test_gives_up_after_the_last_attempt() -> None:
    fetch, calls = _flaky([TransientServiceError(str(n)) for n in range(5)])

    with pytest.raises(TransientServiceError, match="2"):
        with_retry(fetch, attempts=3, sleep=lambda _: None)("u")
    assert len(calls) == 3


def test_permanent_errors_are_not_retried() -> None:
    fetch, calls = _flaky([ServiceUnavailableError("HTTP 404")])

    with pytest.raises(ServiceUnavailableError):
        with_retry(fetch, attempts=3, sleep=lambda _: None)("u")
    assert len(calls) == 1


def test_attempts_must_be_positive() -> None:
    with pytest.raises(ValueError):
        with_retry(lambda url, params=None: {}, attempts=0)
