"""The release build's pure parts. The build itself starts what it packages (installer/build.py)."""

import importlib.util
import struct
import sys
from pathlib import Path

import pytest

BUILD_SCRIPT = Path(__file__).parent.parent / "installer" / "build.py"
_spec = importlib.util.spec_from_file_location("installer_build", BUILD_SCRIPT)
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


def test_ico_file_points_at_each_image() -> None:
    images = {16: b"small", 256: b"the big one"}
    ico = build.ico_file(images)

    assert struct.unpack_from("<HHH", ico) == (0, 1, 2)
    for index, (size, png) in enumerate(images.items()):
        width, _, _, _, _, _, length, offset = struct.unpack_from("<BBBBHHII", ico, 6 + 16 * index)
        assert width == size % 256  # 0 stands for 256
        assert ico[offset : offset + length] == png


def test_version_resource_has_four_numbers() -> None:
    text = build.version_resource("desk-rain-gui", "desk-rain", "1.2.3")
    assert "filevers=(1, 2, 3, 0)" in text
    assert "'desk-rain-gui.exe'" in text


@pytest.mark.skipif(sys.platform != "win32", reason="reads the Windows Python's licence file")
def test_notices_state_the_lgpl_for_qt() -> None:
    notices = build.third_party_notices(["shiboken6", "httpx"])
    assert "GNU Lesser General Public License version 3" in notices
    assert "httpx" in notices and "Redistribution" in notices  # the BSD text itself
