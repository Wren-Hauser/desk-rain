"""The packaged command-line tool's entry point (PyInstaller needs a script, not a function)."""

import sys

from desk_rain.cli.main import main

sys.exit(main())
