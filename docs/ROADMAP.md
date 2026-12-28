# desk-rain Roadmap

desk-rain is a desktop weather app that gets its data from the [Open-Meteo](https://open-meteo.com/) API. It starts as a command-line tool and grows into a desktop GUI. A shared core, independent of any UI, sits underneath both.

## Decisions made

| Topic | Decision |
|---|---|
| Weather data | Open-Meteo Forecast API (`api.open-meteo.com/v1/forecast`) |
| Location | IP geolocation by default. The user can override it with `--city` (resolved by Open-Meteo's Geocoding API) or `--lat/--lon` |
| Architecture | A UI-agnostic core package. The CLI, and later the GUI, are thin front ends on top of it |
| GUI toolkit | Deferred. Chosen at the start of Phase 3 |
| Tooling | `uv` + `pyproject.toml` (with a lockfile) |
| Units | Imperial by default, `--units metric` to switch |

## Target architecture

```
src/desk_rain/
  core/                 # no UI imports allowed here
    models.py           # dataclasses: Location, CurrentWeather, Units
    weather_client.py   # Open-Meteo forecast client
    geocoding.py        # city name -> Location (Open-Meteo Geocoding API)
    location.py         # LocationProvider interface + IP / city / coordinate providers
    wmo_codes.py        # WMO weather code -> description (+ icon key later)
  cli/
    main.py             # argument parsing + terminal rendering only
tests/
```

Rules:
- Front ends depend on `core`, and `core` never depends on a front end.
- Every network call goes through one injected HTTP client, so tests can mock it without touching the real network.
- Location sources share a common `LocationProvider` interface. New sources, such as the Windows Location API or a saved location, can be added later without changing callers.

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
- [ ] `IpLocationProvider`: look up approximate coordinates and a city name from the public IP over HTTPS (choice of service: see open questions)
- [ ] `CityLocationProvider`: `geocoding-api.open-meteo.com/v1/search?name=<city>&count=1`. When nothing matches, show a clear "not found" message
- [ ] `CoordinateLocationProvider`: `--lat` / `--lon`, with range checks
- [ ] Precedence: `--lat/--lon` > `--city` > IP

### Weather
- [ ] Call `/v1/forecast` with `current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m,wind_direction_10m,is_day` and `timezone=auto`
- [ ] Unit parameters: `temperature_unit=fahrenheit`, `wind_speed_unit=mph`, `precipitation_unit=inch` (leave them out for metric)
- [ ] Parse the response into a `CurrentWeather` dataclass, and map the WMO `weather_code` to text
- [ ] Turn wind direction degrees into a compass point

### CLI
- [ ] `argparse` flags: `--city`, `--lat`, `--lon`, `--units {imperial,metric}`, `--json` (raw structured output for scripting)
- [ ] Friendly errors and non-zero exit codes for offline, timeout, API error, and location not found
- [ ] Request timeouts on every call (about 5 s)

### Tests
- [ ] Unit tests for response parsing, WMO mapping, compass conversion and provider precedence
- [ ] HTTP tests for each client using `respx` fixtures (recorded sample responses)
- [ ] No live network calls in the test suite

**Done when:** `uv run desk-rain`, `--city "London"`, and `--units metric` all work, and the tests and lint pass.

## Phase 2: CLI depth and robustness

- [ ] Forecast output: `--hourly` (next 12–24 h) and `--daily` (7-day high/low, precipitation chance, sunrise/sunset)
- [ ] Config file in the per-user config dir (via `platformdirs`): default location, units, preferred output
- [ ] Short-lived cache for weather (about 10 min) and for IP location (about 24 h), to cut API calls and speed up repeat runs
- [ ] Retry with backoff on temporary failures
- [ ] Optional nicer terminal output (`rich`), keeping plain output for pipes
- [ ] Logging behind a `--verbose` flag

## Phase 3: Desktop app MVP

- [ ] **Decision:** choose the GUI toolkit (PySide6, CustomTkinter, tray/widget style, etc.)
- [ ] Main window: current conditions, plus an icon per WMO code (day/night variants from `is_day`)
- [ ] Refresh in the background so network calls never block the UI thread
- [ ] Settings screen backed by the Phase 2 config file
- [ ] Location search box backed by `CityLocationProvider`

## Phase 4: Desktop features

- [ ] System tray icon showing the current temperature
- [ ] Auto-refresh on an interval
- [ ] Multiple saved locations
- [ ] Hourly/daily forecast views and charts
- [ ] Notifications (rain starting soon, severe conditions)
- [ ] Optional: Windows Location API provider for more precise location

## Phase 5: Packaging and distribution

- [ ] Choose a bundler (PyInstaller, Briefcase or Nuitka) and build a Windows executable
- [ ] Installer and Start-menu shortcut. Optional "start with Windows"
- [ ] CI: lint, test and build on push
- [ ] Versioning and release notes. Optional auto-update

---

## Open questions (not blocking Phase 1 unless noted)

1. **IP geolocation service (blocks Phase 1):** it needs HTTPS, no API key, and a free tier. Candidates: `ipinfo.io`, `ipapi.co`. (`ip-api.com`'s free tier is HTTP-only.) Check current terms and limits before choosing.
2. **Open-Meteo licensing:** the free API is for **non-commercial use** with fair-use limits. If desk-rain is ever sold or distributed commercially, it needs a paid API plan.
3. **Platforms:** Windows only, or also macOS/Linux? This affects the GUI toolkit, location providers and packaging.
4. **Attribution:** Open-Meteo data is CC BY 4.0, so the app should credit Open-Meteo (CLI `--about` / GUI About screen).
