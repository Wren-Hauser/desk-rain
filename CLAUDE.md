# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Environment

- Python 3.14, managed by uv (`pyproject.toml` + `uv.lock`, pinned by `.python-version`). Dependencies go in through uv, never pip.
- Windows. Run tools with `uv run` rather than calling `.venv` binaries directly.

## Commands

- Install/sync: `uv sync`
- Run the CLI: `uv run desk-rain`
- Run the desktop app: `uv run desk-rain-gui`
- Tests: `uv run pytest`. For a single test: `uv run pytest tests/test_cli.py::test_version_flag_prints_package_version`
- Lint: `uv run ruff check .` (`--fix` applies safe fixes)
- Format: `uv run black .` (Black formats, ruff only lints; both use line length 100)
- Add a dependency: `uv add <pkg>`, or `uv add --dev <pkg>` for dev tools
- CI (`.github/workflows/ci.yml`) runs on pushes to main and on pull requests. It uses `uv sync --locked`, so commit `uv.lock` with any dependency change.
  - The lint job runs `ruff check`, `black --check`, `uv build` and a check that the wheel includes the icons and both entry points.
  - pytest runs on `windows-latest` and `ubuntu-latest`. Linux needs Qt's runtime libraries (EGL, GL, xkbcommon, fontconfig) even offscreen, and the workflow installs them.

## Layout

- `src/desk_rain/core/`: UI-agnostic logic, including `formatting.py` (value formatters shared by the CLI and GUI) and `alerts.py` (pure "rain soon"/severe-weather alerts, each with a `key` naming the event so a front end shows it once). It must never import from `cli` or `gui`.
- `src/desk_rain/cli/`:
  - `main.py` parses args and does all the wiring. `main(argv)` takes argv and returns an exit code, so tests call it directly.
  - `settings.py` merges flags with the config file.
  - `render.py` (plain text/JSON) and `render_rich.py` (terminal tables) are pure. They share `core/formatting.py` and `render.forecast_tables()` (table cells), so both show the same data.
- `src/desk_rain/gui/` (PySide6). It must never import from `cli`.
  - `app.py`: `main()`, the controller (`create_controller`) and production wiring (`production_services`).
  - `view_model.py`: pure `ViewState -> ViewModel` (pre-formatted text plus the `SceneSpec`), with no Qt.
  - `scene.py`: pure, no Qt. Turns conditions into a `SceneSpec` (clouds, precipitation, wind drift, day phase), and gives the position of every drop, flake, cloud, gust and lightning flash as a **function of time `t`**. There's no per-frame state, so any frame can be reproduced and tested.
  - `card_painter.py`: `render_card(view_model, t, hover, size, dpr) -> QPixmap`. Stateless: the sky, then the at-rest text cross-faded with the details (hourly curve, days). `day_column_at()` hit-tests the day columns, so a click opens that day.
  - `sky_painter.py`: `paint_sky()`, shared by the card and the detail banner. A wider sky gets proportionally more particles and clouds (`scene.widths()`), so it looks as busy as the card. `paint_kit.py`: shared helpers (shadowed text, fonts, pens, icons). Cloud sprites and icons are cached with `lru_cache`.
  - The detail window (opened by clicking the card or the Details menu item):
    - `detail_view_model.py`: pure `(ViewState, selected day) -> DetailViewModel`. Each tile is one small function in `TILE_BUILDERS`; to add a metric, add a builder.
    - `detail_window.py`: builds an ordinary (decorated, resizable) window: banner, day buttons (a `QButtonGroup` whose ids are day indexes), chart, a tile grid.
    - `detail_painter.py`: `render_banner()` and `render_chart()`.
    - `detail_animation.py`: animates the banner; repaints the chart only when its data or size changes. Sizes are polled each tick, so no resize event handler is needed.
  - `animation.py`: the frame timer. It holds one frozen `FrameState` (view model, hover amount, animated flag), eases hover, and picks 30 or 15 fps from the scene. It idles while hidden and redraws still scenes only when something changed.
  - `main_window.py`: the borderless, translucent `Qt.Tool` card, plus helpers to drive it.
  - `menu.py`: `MenuItem` records → `QMenu`. The controller rebuilds the menu from state on `aboutToShow`, and the tray shares the same menu.
  - `tray.py`: tray icon (the temperature drawn as an icon) and notifications. `placement.py`: pure snap/restore arithmetic, plus the window-position JSON file.
  - `settings_dialog.py`: builds the settings form and reads it back.
  - `background.py`: `run_in_background`.
  - `icons.py`: maps WMO codes to bundled Meteocons SVGs in `gui/icons/`. See its `README.md` for the source, licence and a local fix.
- `tests/`: pytest (+ pytest-qt, offscreen via `QT_QPA_PLATFORM` set in `conftest.py`). HTTP is mocked with `respx` (the `mock_api` fixture), and unmocked requests fail. GUI controller tests use real widgets and a real worker thread, with fake `Services`. The autouse `isolated_user_dirs` fixture points config and cache at `tmp_path` and sets retry delays to zero, so tests never touch real user files or sleep. Sample API responses live in `tests/fixtures/`.

## Architecture: functional style

The code is functional, not object-oriented. Keep it that way:
- **Data:** frozen dataclasses with **no methods** (`core/models.py`). Behaviour lives in module-level functions (`location_display_name`) and read-only lookup tables (`UNIT_LABELS`). Build a `Location` with `make_location()`, which validates the coordinates.
- **No service or client classes.** Each API module splits into a pure part (`build_*_params`, `parse_*`), which tests call with plain dicts, and one I/O function that takes a `FetchJson` as its first argument (`search_place`, `locate_by_ip`, `fetch_forecast`).
- **Dependencies are passed in as functions:**
  - `FetchJson = Callable[[url, params], dict]` (`core/http.py`)
  - `LocationSource = Callable[[], Location]`
  - `ForecastFetcher = Callable[[Location, ForecastQuery], Forecast]`

  Bind them with `functools.partial`. Only `cli/main.py`, `gui/app.py` and `core/wiring.py` do wiring.
- **Cross-cutting behaviour wraps `FetchJson`.** `with_retry` (`core/retry.py`) and `with_cache` (`core/cache.py`) each take a `FetchJson` and return one. Add new layers the same way rather than touching the API modules. Test doubles should be closures, not classes.
- **Errors are exceptions.** This was a deliberate choice over Result types. Exception classes in `core/errors.py` are the one allowed use of inheritance.
- **Qt without OO:**
  - Never subclass Qt classes. Build widgets in functions that return a frozen record of widget references (`MainWindowWidgets`), and connect signals to closures.
  - No event overrides either:
    - Dragging, clicking and the context menu come from a transparent `QPushButton` over the card. Between `pressed` and `released` the card follows the pointer (`startSystemMove` does nothing for this window on Windows). `clicked` also fires after a drag, so check `widgets.was_dragged()` first. `customContextMenuRequested` opens the menu.
    - Labels laid over a button (the detail window's day buttons) set `WA_TransparentForMouseEvents`, so clicks reach the button.
    - Hover is polled in the animation tick (`QCursor.pos()`).
    - Moves are seen via `windowHandle().xChanged`/`yChanged`, which drive a debounced snap-and-save.
  - Controller state is one immutable `AppState` in a single-cell holder, replaced through `set_state()`, which also repaints from the pure view model.
  - Cross-thread results go back with `QTimer.singleShot(0, context_object, callback)`, so no custom signals are needed.
- **GUI threading:**
  - All network and disk work goes through `run_in_background` on a 1-thread `QThreadPool`, so requests are serialised and the shared client and cache never race. Widgets are touched only on the UI thread.
  - Every request bumps `AppState.request_id`, and responses from superseded requests are dropped.
  - Bind values into callbacks with `partial`. Never use a lambda over an `except ... as exc` variable: it's unbound when the callback runs.
  - Qt returns `QComboBox` item data as plain `str`, so store `enum.value` and convert back.
- **Painting cost:** the card redraws at up to 30 fps, so keep `render_card` cheap.
  - Batch strokes (`drawLines`/`drawPoints` per brightness bucket).
  - Use flat caps for lines: round caps are ~4× slower to rasterise.
  - Cache anything whose shape doesn't change frame to frame (`_cloud_sprite`, `_icon_pixmap`).
  - Measured on Windows: about 3–4% of one core while animating, about 0.5% with animations off.

## How a request flows

Front ends call only `get_report(locate, fetch_forecast, query, fetch_air_quality=None)` (`core/service.py`). Air quality (`core/air_quality.py`, Open-Meteo's CAMS-based API) is optional: if it fails, the report still comes back, with `air_quality=None`. `resolve_location_source()` (`core/location.py`) returns the `locate` function, picked by precedence: coordinates > city (Open-Meteo geocoding) > IP lookup (ipinfo.io, no token). It fetches nothing until that function is called.

- **Settings:** precedence is CLI flags > config file > defaults (`cli/settings.py`). Any location flag replaces the config's location entirely. The config is `config.toml` in the platformdirs user config dir (`desk-rain config path` prints it), and it's validated strictly: unknown keys are errors.
  - The CLI only reads it. The GUI writes it through `save_config_updates()` and `save_places()`, both via `_rewrite_config()` (tomlkit, keeping comments, atomic replace). The pure `update_config_text()`/`replace_places_text()` validate the result before anything is written.
  - `[desktop]` (always_on_top, animations, notifications) and `[[places]]` (saved places) are desktop-only; the CLI ignores them.
  - The GUI's search and saved places pick a temporary place to show. Settings sets the default ("My location").
  - Window position isn't a preference: it lives in `window.json` in the platformdirs user state dir.
- **HTTP stack:** `core/wiring.build_fetch_json()` composes `get_json` (one `httpx.Client`, 5 s timeout) → `with_retry` (3 attempts, backoff 0.5 s/1 s, `TransientServiceError` only) → `with_cache`. The cache is outermost, so a hit skips the network entirely.
- **Retries:** timeouts, connection errors and 5xx raise `TransientServiceError` and are retried. Other 4xx, including 429, raise plain `ServiceUnavailableError` and aren't (ipinfo's limits are monthly).
- **Cache:** raw JSON payloads (not parsed models), one file per request in the platformdirs user cache dir. TTLs are per URL in `CACHE_TTL_SECONDS`: forecast 10 min, air quality 30 min, IP 1 day, geocoding 30 days. `--refresh` skips reads but still writes. Cache failures are logged and ignored, never raised.
- **Output:** `auto` uses rich when stdout is a TTY and plain text otherwise. `--plain` and `--json` force a format. JSON keys are `location`, `current`, `hourly`, `daily` (lists, empty when not requested).
- **Logging:** module loggers under `desk_rain`. `--verbose` attaches a stderr handler only for the duration of `main()`.
- **Errors:** core functions raise only `DeskRainError` subclasses, with messages fit to show the user. The CLI catches `DeskRainError`, prints it to stderr and exits 1; argparse usage errors exit 2.
- **Units:** imperial is the default. Open-Meteo defaults to metric, so only imperial sends unit params. Display symbols come from `UNIT_LABELS`, not from the API's `*_units`.
- **Forecast shape:** `ForecastQuery.hourly_hours` counts hours from now (`forecast_hours`); `hourly_days` asks for whole days from midnight (no `forecast_hours`). The desktop app fetches 7 whole days for the detail window, and the card takes its next 12 hours from that (`view_model.hours_from_now`).
- **Extra detail is optional.** Pressure, UV, gusts, visibility, amounts and so on are listed once in the `_*_EXTRAS` tables in `weather_client.py`, and they parse as `None` when absent. That way older cached responses and the CLI fixtures still parse.

## API quirks (checked against the live APIs)

- Forecast times (`current.time`, `hourly.time`, `daily.sunrise`/`sunset`) are local wall-clock times with no offset. The offset comes separately in `utc_offset_seconds` and `timezone_abbreviation`.
- Hourly and daily data are parallel arrays. Values can be `null`. `forecast_hours` counts from the current hour, and `forecast_days` from today.
- Polar night/day: `sunrise == sunset` (both midnight), which is parsed as `None`.
- Geocoding with no match returns HTTP 200 and leaves out the `results` key.
- Units that don't follow the unit params: `pressure_msl` is always hPa (`format_pressure` converts to inHg). `visibility` is in feet with imperial units and metres otherwise. `snowfall_sum` is in inches (imperial) or centimetres, not mm.
- Daily `rain_sum` leaves out `showers_sum`; the parser adds them together.
- Air quality: `forecast_days` is at most 7, but the models reach only about 5 days. Later hours come back as `null`.
- ipinfo `loc` is a `"lat,lon"` string, and it's missing for private ("bogon") IPs.
- Windows: piped stdout defaults to cp1252, so the CLI forces UTF-8 output (`_use_utf8_output`).

## Directive

This is a repo for building a desktop weather app. See `docs/ROADMAP.md` for phases and the decisions already made (Open-Meteo API, a UI-agnostic `core` package with the CLI/GUI as thin front ends, uv + pyproject.toml, imperial units by default).

You are a senior software engineer with 15 years of experience.
Your goal is to write production-quality, maintainable, and readable code.
When I give you a task:
1. Write clean, idiomatic code in the requested language in a functional style rather than object oriented.
2. Follow established design patterns where relevant.
3. Add concise comments for non-obvious parts.
4. Use descriptive variable and function names.
5. Make the code easy to extend and test.
6. Suggest at least one improvement for scalability or clarity after the code.