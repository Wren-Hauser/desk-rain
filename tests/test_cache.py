from pathlib import Path

import pytest

from desk_rain.core.cache import cache_key, with_cache

URL = "https://api.example.test/data"


def make_clock(start: float = 1_000_000.0):
    """A controllable stand-in for ``time.time``: returns (clock, advance)."""
    now = [start]

    def advance(seconds: float) -> None:
        now[0] += seconds

    return (lambda: now[0]), advance


@pytest.fixture
def counting_fetch():
    calls: list[tuple[str, object]] = []

    def fetch(url, params=None):
        calls.append((url, params))
        return {"call": len(calls)}

    return fetch, calls


def _cached(fetch, cache_dir: Path, clock, *, ttl: float | None = 60, read_cached=True):
    return with_cache(
        fetch, cache_dir=cache_dir, ttl_for_url=lambda url: ttl, read_cached=read_cached,
        clock=clock,
    )  # fmt: skip


def test_second_call_within_ttl_is_served_from_cache(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    cached = _cached(fetch, tmp_path, make_clock()[0])

    assert cached(URL, {"a": 1}) == {"call": 1}
    assert cached(URL, {"a": 1}) == {"call": 1}
    assert len(calls) == 1


def test_expired_entry_is_refetched(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    clock, advance = make_clock()
    cached = _cached(fetch, tmp_path, clock, ttl=60)

    cached(URL)
    advance(60)
    assert cached(URL) == {"call": 2}


def test_different_params_are_different_entries(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    cached = _cached(fetch, tmp_path, make_clock()[0])

    cached(URL, {"units": "metric"})
    cached(URL, {"units": "imperial"})
    assert len(calls) == 2


def test_refresh_skips_reads_but_still_writes(tmp_path, counting_fetch) -> None:
    """Each call builds a new wrapper, like separate runs: entries persist on disk."""
    fetch, calls = counting_fetch
    clock, advance = make_clock()
    _cached(fetch, tmp_path, clock)(URL)

    assert _cached(fetch, tmp_path, clock, read_cached=False)(URL) == {"call": 2}
    assert _cached(fetch, tmp_path, clock)(URL) == {"call": 2}  # the refreshed value


def test_urls_without_ttl_are_never_cached(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    cached = _cached(fetch, tmp_path, make_clock()[0], ttl=None)

    cached(URL)
    cached(URL)
    assert len(calls) == 2
    assert not tmp_path.exists() or not any(tmp_path.iterdir())


def test_clock_going_backwards_invalidates_entry(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    clock, advance = make_clock()
    cached = _cached(fetch, tmp_path, clock)

    cached(URL)
    advance(-10)
    assert cached(URL) == {"call": 2}


def test_corrupt_entry_is_ignored_and_replaced(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    clock, advance = make_clock()
    cached = _cached(fetch, tmp_path, clock)
    cached(URL)
    (entry,) = tmp_path.glob("*.json")
    entry.write_text("{not json", encoding="utf-8")

    assert cached(URL) == {"call": 2}
    assert cached(URL) == {"call": 2}


def test_unwritable_cache_dir_still_returns_data(tmp_path, counting_fetch) -> None:
    fetch, calls = counting_fetch
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the cache dir should be", encoding="utf-8")

    assert _cached(fetch, blocked, make_clock()[0])(URL) == {"call": 1}


def test_cache_key_ignores_param_order() -> None:
    assert cache_key(URL, {"a": 1, "b": 2}) == cache_key(URL, {"b": 2, "a": 1})
    assert cache_key(URL, None) == URL
