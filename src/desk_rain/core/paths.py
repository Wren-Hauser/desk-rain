"""Per-user file locations (resolved by platformdirs, e.g. %APPDATA% / %LOCALAPPDATA% on Windows)."""

from pathlib import Path

import platformdirs

APP_NAME = "desk-rain"


def default_config_path() -> Path:
    # appauthor=False avoids a redundant "desk-rain\desk-rain" nesting on Windows.
    return platformdirs.user_config_path(APP_NAME, appauthor=False) / "config.toml"


def default_cache_dir() -> Path:
    return platformdirs.user_cache_path(APP_NAME, appauthor=False) / "http"


def default_state_dir() -> Path:
    """App-managed state that isn't a user preference (e.g. where the window was left)."""
    return platformdirs.user_state_path(APP_NAME, appauthor=False)
