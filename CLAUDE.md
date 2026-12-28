# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Environment

- Python 3.14, managed by uv (`pyproject.toml` + `uv.lock`, pinned by `.python-version`). Dependencies go in through uv, never pip.
- Windows. Run tools with `uv run` rather than calling `.venv` binaries directly.

## Commands

- Install/sync: `uv sync`
- Run the CLI: `uv run desk-rain`
- Tests: `uv run pytest`. For a single test: `uv run pytest tests/test_cli.py::test_version_flag_prints_package_version`
- Lint: `uv run ruff check .` (`--fix` applies safe fixes)
- Format: `uv run black .` (Black formats, ruff only lints; both use line length 100)
- Add a dependency: `uv add <pkg>`, or `uv add --dev <pkg>` for dev tools

## Layout

- `src/desk_rain/core/`: UI-agnostic logic. It must never import from `cli` or a GUI.
- `src/desk_rain/cli/`: `main.py` parses args and wires things together. `main(argv)` takes argv and returns an exit code, so tests call it directly. `render.py` holds pure formatting functions.
- `tests/`: pytest. HTTP is mocked with `respx` (the `mock_api` fixture in `conftest.py`), and unmocked requests fail. Sample API responses live in `tests/fixtures/`.

## Architecture: functional style

The code is functional, not object-oriented. Keep it that way:
- **Data:** frozen dataclasses with **no methods** (`core/models.py`). Behaviour lives in module-level functions (`location_display_name`) and read-only lookup tables (`UNIT_LABELS`). Build a `Location` with `make_location()`, which validates the coordinates.
- **No service or client classes.** Each API module splits into a pure part (`build_*_params`, `parse_*_response`), which tests call with plain dicts, and one I/O function that takes the `httpx.Client` as its first argument (`search_place`, `locate_by_ip`, `fetch_current_weather`).
- **Dependencies are passed in as functions.** `LocationSource = Callable[[], Location]` and `WeatherFetcher = Callable[[Location, Units], CurrentWeather]`. Bind them with `functools.partial`; only `cli/main.py` does that wiring.
- **Errors are exceptions.** This was a deliberate choice over Result types. Exception classes in `core/errors.py` are the one allowed use of inheritance.

## How a request flows

Front ends call only `get_current_report(locate, fetch_weather, units)` (`core/service.py`). `resolve_location_source()` (`core/location.py`) returns the `locate` function, picked by precedence: `--lat/--lon` > `--city` (Open-Meteo geocoding) > IP lookup (ipinfo.io, no token). It fetches nothing until that function is called.

- **HTTP:** every request goes through one `httpx.Client` from `core/http.create_http_client()`, with a 5 s timeout. Always use `core/http.get_json()`, which turns network, HTTP and JSON failures into `ServiceUnavailableError`.
- **Errors:** core functions raise only `DeskRainError` subclasses, with messages fit to show the user. The CLI catches `DeskRainError`, prints it to stderr and exits 1; argparse usage errors exit 2.
- **Units:** imperial is the default. Open-Meteo defaults to metric, so only imperial sends unit params. Display symbols come from `UNIT_LABELS`, not from the API's `current_units`.

## API quirks (checked against the live APIs)

- Forecast `current.time` is local wall-clock time with no offset. The offset comes separately in `utc_offset_seconds` and `timezone_abbreviation`.
- Geocoding with no match returns HTTP 200 and leaves out the `results` key.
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