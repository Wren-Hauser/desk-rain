# desk-rain

[![CI](https://github.com/Wren-Hauser/desk-rain/actions/workflows/ci.yml/badge.svg)](https://github.com/Wren-Hauser/desk-rain/actions/workflows/ci.yml)

A desktop weather app powered by [Open-Meteo](https://open-meteo.com/), with a matching command-line tool. See [docs/ROADMAP.md](docs/ROADMAP.md) for what's planned.

## Desktop app

```sh
desk-rain-gui
```

The window shows the current weather for your default location: the one in Settings, otherwise found from your IP address.

- **Search:** type a place and press Enter. If several places share the name, you choose one from a list. **My location** goes back to your default.
- **Refresh** (F5) fetches fresh data, skipping the cache.
- **Settings…** sets your default location and units. They're saved to the same config file the command line uses, and any comments in it are kept.

## Command line

```sh
desk-rain                          # current weather where you are (located by IP address)
desk-rain --city London            # somewhere else
desk-rain --lat 64.15 --lon -21.94 # exact coordinates
desk-rain --hourly --daily         # add the next 12 hours and the next 7 days
desk-rain --units metric           # °C, km/h, mm (default: imperial)
desk-rain --json                   # machine-readable output (--plain forces plain text)
desk-rain --refresh                # ignore cached data
desk-rain --verbose                # log requests and cache hits to stderr
```

Results are cached briefly (weather for 10 minutes, your IP location for a day), so repeat runs are fast. Use `--refresh` after changing networks.

### Configuration

Defaults live in a TOML file shared by the desktop app and the command line. Edit it by hand or through the app's Settings. Command-line flags always override it.

```sh
desk-rain config init   # write a commented starter file
desk-rain config path   # show where it lives
```

```toml
[location]
city = "Denver"        # or latitude/longitude; leave unset to use your IP address

[display]
units = "metric"
format = "auto"        # "auto" (tables on a terminal), "plain" or "json"
hourly = true
daily = false
```

## Development

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync              # create .venv and install dependencies
uv run desk-rain     # run the CLI
uv run desk-rain-gui # run the desktop app
uv run pytest        # run tests
uv run ruff check .  # lint
uv run black .       # format
```

Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0). Weather icons are [Meteocons](https://github.com/basmilius/weather-icons) by Bas Milius (MIT; see `src/desk_rain/gui/icons/`).
