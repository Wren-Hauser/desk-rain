# Weather icons

These icons are [Meteocons](https://github.com/basmilius/weather-icons) by Bas Milius, released under the MIT licence (see `LICENSE` in this folder). The files come from the "fill" style of the npm package `@meteocons/svg-static` version 0.1.0.

Only the icons that `desk_rain/gui/icons.py` maps WMO weather codes to are included.

## Changes from upstream

- `fog-day.svg` and `fog-night.svg`: the mask rectangle's fill changed from `black` to `white`. The upstream files use `mask-type:alpha`, which Qt's SVG renderer ignores (it treats masks by luminance), so the sun and moon disappeared. A white rectangle reads as "fully visible" under both interpretations, so the icon looks the same everywhere.
