# desk-rain

A desktop weather app powered by [Open-Meteo](https://open-meteo.com/). It currently runs as a command-line tool; see [docs/ROADMAP.md](docs/ROADMAP.md) for what's planned.

## Development

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync              # create .venv and install dependencies
uv run desk-rain     # run the CLI
uv run pytest        # run tests
uv run ruff check .  # lint
uv run black .       # format
```

Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
