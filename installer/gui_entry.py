"""The packaged desktop app's entry point (PyInstaller needs a script, not a function)."""

import sys

from desk_rain.gui.app import main

sys.exit(main())
