"""On-disk response cache for ``FetchJson`` functions.

Raw API payloads are cached (not parsed models), so one generic layer serves every API and
parsing stays pure and always runs. Each entry is a small JSON file named by a hash of the
request. Caching is best-effort: unreadable or unwritable entries are logged and ignored,
never surfaced to the user.
"""

import hashlib
import json
import logging
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from desk_rain.core.http import FetchJson, QueryParams

logger = logging.getLogger(__name__)

_ENTRY_FORMAT_VERSION = 1

type Clock = Callable[[], float]
type TtlPolicy = Callable[[str], float | None]  # url -> max age in seconds; None = don't cache


def with_cache(
    fetch_json: FetchJson,
    *,
    cache_dir: Path,
    ttl_for_url: TtlPolicy,
    read_cached: bool = True,
    clock: Clock = time.time,
) -> FetchJson:
    """Wrap ``fetch_json`` with a disk cache.

    ``read_cached=False`` skips lookups but still stores fresh responses (``--refresh``).
    """

    def fetch_with_cache(url: str, params: QueryParams = None) -> dict[str, Any]:
        max_age = ttl_for_url(url)
        if max_age is None:
            return fetch_json(url, params)

        key = cache_key(url, params)
        entry_path = cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
        if read_cached:
            cached = read_cache_entry(entry_path, key=key, max_age=max_age, now=clock())
            if cached is not None:
                logger.debug("cache hit: %s", key)
                return cached
        logger.debug("cache miss: %s", key)

        payload = fetch_json(url, params)
        write_cache_entry(entry_path, key=key, payload=payload, now=clock())
        return payload

    return fetch_with_cache


def cache_key(url: str, params: QueryParams) -> str:
    """Pure: a stable key, independent of parameter order."""
    if not params:
        return url
    return f"{url}?{urlencode(sorted((name, str(value)) for name, value in params.items()))}"


def read_cache_entry(path: Path, *, key: str, max_age: float, now: float) -> dict[str, Any] | None:
    """Return the cached payload if present, intact, for ``key`` and younger than ``max_age``."""
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.debug("ignoring unreadable cache entry %s: %s", path, exc)
        return None

    if not (
        isinstance(entry, dict)
        and entry.get("version") == _ENTRY_FORMAT_VERSION
        and entry.get("key") == key
        and isinstance(entry.get("stored_at"), (int, float))
        and isinstance(entry.get("payload"), dict)
    ):
        return None
    # A negative age means the clock went backwards; treat the entry as stale.
    age = now - entry["stored_at"]
    return entry["payload"] if 0 <= age < max_age else None


def write_cache_entry(path: Path, *, key: str, payload: dict[str, Any], now: float) -> None:
    entry = {"version": _ENTRY_FORMAT_VERSION, "key": key, "stored_at": now, "payload": payload}
    temp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file and rename, so a crash never leaves a half-written entry.
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)
            json.dump(entry, temp_file)
        os.replace(temp_path, path)
    except OSError as exc:
        logger.debug("could not write cache entry %s: %s", path, exc)
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
