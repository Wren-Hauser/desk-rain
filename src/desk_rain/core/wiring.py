"""Composition shared by every front end: the layered ``FetchJson`` and its cache policy, so the
CLI and a future GUI get identical network behaviour."""

from functools import partial
from pathlib import Path

import httpx

from desk_rain.core.air_quality import AIR_QUALITY_URL
from desk_rain.core.cache import with_cache
from desk_rain.core.geocoding import GEOCODING_URL
from desk_rain.core.http import FetchJson, get_json
from desk_rain.core.location import IPINFO_URL
from desk_rain.core.retry import with_retry
from desk_rain.core.weather_client import FORECAST_URL

_MINUTE = 60
_DAY = 24 * 60 * _MINUTE

CACHE_TTL_SECONDS: dict[str, float] = {
    FORECAST_URL: 10 * _MINUTE,  # Open-Meteo refreshes current conditions every 15 min
    AIR_QUALITY_URL: 30 * _MINUTE,  # hourly data; the models update a few times a day
    IPINFO_URL: 1 * _DAY,  # long enough to save requests; --refresh after changing networks
    GEOCODING_URL: 30 * _DAY,  # place coordinates essentially never change
}


def build_fetch_json(
    http_client: httpx.Client, *, cache_dir: Path, read_cached: bool = True
) -> FetchJson:
    """HTTP -> retry -> disk cache. The cache is outermost, so a hit skips the network entirely."""
    return with_cache(
        with_retry(partial(get_json, http_client)),
        cache_dir=cache_dir,
        ttl_for_url=CACHE_TTL_SECONDS.get,
        read_cached=read_cached,
    )
