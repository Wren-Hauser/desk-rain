import json
import os
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from desk_rain.core.http import FetchJson, get_json

FIXTURES_DIR = Path(__file__).parent / "fixtures"

# GUI tests render without opening real windows. Must be set before Qt starts.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The offscreen platform has no font directory of its own; on Windows, use the system's, so
# text really renders (and Qt doesn't warn on every test).
if os.name == "nt":
    os.environ.setdefault(
        "QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    )


@pytest.fixture(autouse=True)
def isolated_user_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Never touch the real user config/cache, and never really sleep between retries."""
    monkeypatch.setattr(
        "desk_rain.cli.main.default_config_path", lambda: tmp_path / "config" / "config.toml"
    )
    monkeypatch.setattr("desk_rain.cli.main.default_cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr("desk_rain.core.retry.DEFAULT_BASE_DELAY_SECONDS", 0)
    return tmp_path


@pytest.fixture
def load_fixture() -> Callable[[str], dict[str, Any]]:
    def load(name: str) -> dict[str, Any]:
        return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))

    return load


@pytest.fixture
def mock_api() -> Iterator[respx.MockRouter]:
    """Intercept all httpx traffic; any request without a matching route fails the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def http_client() -> Iterator[httpx.Client]:
    with httpx.Client() as client:
        yield client


@pytest.fixture
def fetch_json(http_client: httpx.Client) -> FetchJson:
    """Plain HTTP fetcher (no retry, no cache) for testing the API modules."""
    return partial(get_json, http_client)
