# desk-rain

[![CI](https://github.com/Wren-Hauser/desk-rain/actions/workflows/ci.yml/badge.svg)](https://github.com/Wren-Hauser/desk-rain/actions/workflows/ci.yml)

A desktop weather app powered by [Open-Meteo](https://open-meteo.com/), with a matching command-line tool. See [docs/ROADMAP.md](docs/ROADMAP.md) for what's planned.

## Install

On 64-bit Windows, download from the [releases page](https://github.com/Wren-Hauser/desk-rain/releases):

- **`desk-rain-<version>-setup.exe`** installs it for you alone (no administrator rights needed), with a Start menu entry and, if you like, starting when you sign in.
- **`desk-rain-<version>-windows-x64.zip`** needs no installing: unzip it and run `desk-rain-gui.exe`.

The files aren't signed yet, so Windows may warn that the publisher is unknown: choose **More info**, then **Run anyway**. Both include the `desk-rain` command-line tool, in the same folder as the app.

## Desktop app

```sh
desk-rain-gui
```

A small borderless card that sits in a corner of your screen. Its background is a living sky: rain and snow fall and lean with the wind, clouds drift, gusts streak past, lightning flashes, fog rolls by. The colours follow the time of day, including golden hour around sunrise and sunset.

- **Glance:** temperature, conditions and today's high and low.
- **Hover:** the card fades to the next 12 hours (a temperature curve with rain chances) and the next 5 days.
- **Click** the card (or a day on it) to open the **detail window** in its place: a full-size view painted over the same animated sky, with 7 days to click through. For each day it shows:
  - an hour-by-hour chart: temperature, plus precipitation amounts and chances
  - a cloud view: the sky at any hour of the day, with the forecast low, mid and high cloud drifting on the wind. Drag across it to scrub through the day, or press play
  - feels-like, precipitation (rain and snow amounts, how many hours), wind and gusts, humidity and dew point
  - pressure and its trend, UV index, air quality (US AQI, about 5 days ahead), visibility, cloud cover, and daylight and sunshine

  The window is borderless: drag the sky at the top to move it (double-click there to maximize), and drag an edge to resize it. Click the place name at the top left to switch between My location and saved places, search for a new one, or save the place on show. Use ← and → to change day. Esc, closing or minimizing the window brings the card back, and the window reopens where you left it, at the same size.
- **Move it:** drag it anywhere. Near an edge it snaps neatly into place, and it remembers where you left it.
- **Right-click** (or the tray icon):
  - Details
  - Refresh (F5)
  - Search for a place: if several places share the name, you pick one
  - **Places**: switch between saved places and My location, or save the place you're looking at
  - Keep on top
  - Settings, About and Quit
- **Tray icon:** shows the current temperature. Click it to hide or show the card (or to go back to it from the detail window).
- **Notifications:** rain or snow likely within the hour, and severe weather (thunderstorms, heavy rain or snow, strong wind). Each event is announced once.
- **Auto-refresh:** every 10 minutes.
- **Settings:** your default location, units, keep-on-top, animations (turn them off to save battery) and notifications. They're saved to the same config file the command line uses, and any comments in it are kept.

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

[desktop]              # desktop app only
always_on_top = false
animations = true
notifications = true

[[places]]             # saved places; the app's Places menu manages these
city = "Paris"
country = "FR"
latitude = 48.8534
longitude = 2.3488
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
uv run --group package python installer/build.py  # build the Windows release into dist/
```

Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0). Air quality data: Copernicus Atmosphere Monitoring Service, via Open-Meteo. Weather icons are [Meteocons](https://github.com/basmilius/weather-icons) by Bas Milius (MIT; see `src/desk_rain/gui/icons/`).
