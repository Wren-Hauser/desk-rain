"""Entry point for the ``desk-rain`` command."""

import argparse
from collections.abc import Sequence

from desk_rain import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="desk-rain",
        description="Show the current weather for your location (data by Open-Meteo.com).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code.

    ``argv`` is injectable so tests can call ``main`` directly instead of spawning a process.
    """
    build_parser().parse_args(argv)
    # Weather lookup arrives in Phase 1; until then the command is a working stub.
    print("desk-rain: weather lookup is not implemented yet (see docs/ROADMAP.md, Phase 1).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
