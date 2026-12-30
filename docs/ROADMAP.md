# desk-rain Roadmap

desk-rain is a desktop weather app that gets its data from the [Open-Meteo](https://open-meteo.com/) API. It started as a command-line tool and grew into a desktop GUI. A shared core, independent of any UI, sits underneath both.

**Status:** Phases 0–4 are done (PRs #1–#5), plus a detail window. CI runs on every pull request (PR #6). Next up is Phase 5: packaging and distribution.

## Decisions made

| Topic | Decision |
|---|---|
| Weather data | Open-Meteo Forecast API (`api.open-meteo.com/v1/forecast`), plus its Air Quality API (CAMS) for the detail window. Air quality is optional: the weather shows without it |
| Location | IP geolocation by default. The user can override it with `--city` (resolved by Open-Meteo's Geocoding API) or `--lat/--lon` |
| Architecture | A UI-agnostic core package. The CLI and the GUI are thin front ends on top of it |
| GUI toolkit | PySide6 (`pyside6-essentials`), used functionally: widgets built by functions, signals connected to plain functions, no Qt subclasses |
| Platforms | Windows first. Avoid Windows-only APIs so macOS and Linux stay possible |
| Weather icons | Meteocons by Bas Milius (MIT), bundled in `gui/icons/` |
| Settings | One shared `config.toml`. The GUI edits it with tomlkit, keeping comments |
| Architecture style | Functional: frozen dataclasses with no methods, pure functions, dependencies passed in as functions |
| Tooling | `uv` + `pyproject.toml` (with a lockfile) |
| Units | Imperial by default, `--units metric` to switch |
| Desktop presence | A borderless card that sits in a screen corner, with an animated sky, details on hover, and a tray icon. Stays in normal window stacking unless "Keep on top" is on |
| CI | GitHub Actions: lint, format check and wheel build on Linux; pytest on Windows and Linux |

## Architecture

```
src/desk_rain/
  core/                 # no UI imports allowed here
    models.py           # frozen dataclasses: Location, CurrentWeather, Forecast, WeatherReport...
    http.py             # FetchJson type + the one httpx-backed implementation
    retry.py, cache.py  # FetchJson -> FetchJson wrappers
    wiring.py           # composes get_json -> with_retry -> with_cache
    weather_client.py   # Open-Meteo forecast: build params, parse, fetch
    geocoding.py        # city name -> Location (Open-Meteo Geocoding API)
    location.py         # LocationSource functions: IP / city / coordinates, and their precedence
    service.py          # get_report(): the one entry point front ends call
    config.py           # config.toml: strict parsing, comment-preserving writes
    air_quality.py      # Open-Meteo Air Quality API (optional extra)
    alerts.py           # report -> notifications (rain soon, severe weather)
    formatting.py, wmo_codes.py, compass.py, paths.py, errors.py
  cli/                  # argparse wiring, settings merge, plain/rich/JSON rendering
  gui/
    app.py              # controller + production wiring
    view_model.py       # pure ViewState -> ViewModel
    scene.py            # pure animated-sky geometry (no Qt)
    detail_view_model.py  # pure (state, day) -> detail window content
    cloud_scene.py, cloud_player.py  # pure cloud-view geometry, scrubbing and playback
    detail_layout.py, places.py  # pure detail-window geometry and place-picker choices
    sky_painter.py, card_painter.py, detail_painter.py, cloud_painter.py, animation.py, detail_animation.py,
    main_window.py, detail_window.py, placement.py, tray.py, menu.py, settings_dialog.py
tests/
```

Rules:
- Front ends depend on `core`, and `core` never depends on a front end.
- Every network call goes through an injected `FetchJson` function, so tests can mock it without touching the real network.
- Location sources are plain `LocationSource` functions (`() -> Location`). New sources, such as the Windows Location API, can be added without changing callers.

---

## Phase 0: Project setup

- [x] `git init` and add a `.gitignore` (`.venv/`, `__pycache__/`, `.idea/workspace.xml`, etc.)
- [x] `uv init --package` and switch to a `src/` layout. Set `requires-python = ">=3.14"`
- [x] Runtime dependency: `httpx`
- [x] Dev dependencies: `pytest`, `respx` (mocks httpx), `ruff` (lint), `black` (format, matching the PyCharm config)
- [x] Console entry point: `[project.scripts] desk-rain = "desk_rain.cli.main:main"`
- [x] Remove the PyCharm sample `main.py`
- [x] Update `CLAUDE.md` with the real commands (`uv run desk-rain`, `uv run pytest`, `uv run ruff check .`)

## Phase 1: Current weather in the CLI (MVP)

Goal: `desk-rain` prints the current conditions for the user's location.

```
$ desk-rain
Denver, Colorado, US
Partly cloudy · 41°F (feels like 36°F)
Humidity 48% · Wind 9 mph NW · Precip 0.00 in
Updated 2:15 PM MST
```

### Location

The provider names below are from the original plan. A later refactor made them functions (`locate_by_ip`, `search_place`, `resolve_location_source`).

- [x] `IpLocationProvider`: look up approximate coordinates and a city name from the public IP over HTTPS (choice of service: see open questions)
- [x] `CityLocationProvider`: `geocoding-api.open-meteo.com/v1/search?name=<city>&count=1`. When nothing matches, show a clear "not found" message
- [x] `CoordinateLocationProvider`: `--lat` / `--lon`, with range checks
- [x] Precedence: `--lat/--lon` > `--city` > IP

### Weather
- [x] Call `/v1/forecast` with `current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m,wind_direction_10m,is_day` and `timezone=auto`
- [x] Unit parameters: `temperature_unit=fahrenheit`, `wind_speed_unit=mph`, `precipitation_unit=inch` (leave them out for metric)
- [x] Parse the response into a `CurrentWeather` dataclass, and map the WMO `weather_code` to text
- [x] Turn wind direction degrees into a compass point

### CLI
- [x] `argparse` flags: `--city`, `--lat`, `--lon`, `--units {imperial,metric}`, `--json` (raw structured output for scripting)
- [x] Friendly errors and non-zero exit codes for offline, timeout, API error, and location not found
- [x] Request timeouts on every call (about 5 s)

### Tests
- [x] Unit tests for response parsing, WMO mapping, compass conversion and provider precedence
- [x] HTTP tests for each client using `respx` fixtures (recorded sample responses)
- [x] No live network calls in the test suite

**Done when:** `uv run desk-rain`, `--city "London"`, and `--units metric` all work, and the tests and lint pass.

## Phase 2: CLI depth and robustness

- [x] Forecast output: `--hourly` (next 12–24 h) and `--daily` (7-day high/low, precipitation chance, sunrise/sunset)
- [x] Config file in the per-user config dir (via `platformdirs`): default location, units, preferred output
- [x] Short-lived cache for weather (about 10 min) and for IP location (about 24 h), to cut API calls and speed up repeat runs
- [x] Retry with backoff on temporary failures
- [x] Optional nicer terminal output (`rich`), keeping plain output for pipes
- [x] Logging behind a `--verbose` flag

## Phase 3: Desktop app MVP

- [x] **Decision:** choose the GUI toolkit. Chose PySide6
- [x] Main window: current conditions, plus an icon per WMO code (day/night variants from `is_day`)
- [x] Refresh in the background so network calls never block the UI thread
- [x] Settings screen backed by the Phase 2 config file
- [x] Location search box backed by Open-Meteo geocoding (up to 5 matches; ambiguous names offer a choice)

## Phase 4: Desktop features

- [x] System tray icon showing the current temperature (click to show/hide; shares the card's menu)
- [x] Auto-refresh on an interval (10 minutes, through the cache)
- [x] Multiple saved locations (`[[places]]` in the config; Places menu)
- [x] Hourly/daily forecast views and charts (on hover: 12-hour temperature curve with rain chances, 5 days)
- [x] Notifications (rain starting soon, severe conditions), each event shown once
- [x] Redesign: a borderless corner card with an animated sky (rain, snow, sleet, hail, wind, fog, lightning, day/golden hour/night). It snaps to screen edges and remembers its position
- [x] Detail window: a full-size view with 7 days to click through, opened by clicking the card or one of its days. It takes the card's place (minimize or close it to get the card back) and is painted over the same animated sky, with glass panels, cross-fades between days, and a place menu for saved places and search. It's borderless, with its own window controls. Each day has an animated banner, an hour-by-hour chart (temperature, precipitation amounts and chances), and tiles: feels like, precipitation (rain/snow amounts, hours), wind and gusts, humidity and dew point, pressure and trend, UV index, air quality (Open-Meteo/CAMS, US AQI), visibility, cloud cover, daylight and sunshine
- [x] Cloud view in the detail window: the selected day's sky from real cloud cover by height (low, mid, high), light and wind, with a timeline to scrub or play
- [ ] Optional: Windows Location API provider for more precise location (deferred)

## Phase 5: Packaging and distribution

- [x] Choose a bundler and build a Windows executable. Chose PyInstaller, as a folder rather than one exe (faster start, and Qt's DLLs stay replaceable, as the LGPL asks)
- [x] Installer and Start-menu shortcut. Optional "start with Windows" (Inno Setup, per user, no administrator rights)
- [x] Release workflow: a `v*` tag builds the installer and portable zip onto a draft GitHub release
- [ ] Code signing. Until then Windows SmartScreen warns about the download
- [x] CI: lint, test and build on push (GitHub Actions: ruff and Black, pytest on Windows and Linux, wheel build check).
- [ ] Dependabot for GitHub Actions, so the SHA-pinned `setup-uv` gets update PRs
- [ ] Require the CI checks before merging (branch protection on `main`)
- [ ] Versioning and release notes. Optional auto-update

---

## Open questions

1. ~~**IP geolocation service:**~~ Decided in Phase 1: ipinfo.io (HTTPS, no token).
2. **Open-Meteo licensing:** the free API is for **non-commercial use** with fair-use limits. If desk-rain is ever sold or distributed commercially, it needs a paid API plan.
3. ~~**Platforms:**~~ Decided in Phase 3: Windows first, keeping the code portable.
4. **Attribution:** Open-Meteo data is CC BY 4.0, and air quality comes from the Copernicus Atmosphere Monitoring Service. The GUI credits them (and the Meteocons icons) in the card's hover details, the detail window's footer and the About dialog, and the README credits them too. The CLI has no `--about` yet.
