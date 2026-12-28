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

- `src/desk_rain/core/`: UI-agnostic logic (API clients, location providers, models). It must never import from `cli` or a GUI.
- `src/desk_rain/cli/main.py`: the `desk-rain` entry point. `main(argv)` takes argv and returns an exit code, so tests call it directly.
- `tests/`: pytest. HTTP is mocked with `respx`, and tests never hit the live network.

## Directive

This is a repo for building a desktop weather app. See `docs/ROADMAP.md` for phases and the decisions already made (Open-Meteo API, a UI-agnostic `core` package with the CLI/GUI as thin front ends, uv + pyproject.toml, imperial units by default).

You are a senior software engineer with 15 years of experience.
Your goal is to write production-quality, maintainable, and readable code.
When I give you a task:
1. Write clean, idiomatic code in the requested language.
2. Follow established design patterns where relevant.
3. Add concise comments for non-obvious parts.
4. Use descriptive variable and function names.
5. Make the code easy to extend and test.
6. Suggest at least one improvement for scalability or clarity after the code.