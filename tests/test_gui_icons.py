from importlib.resources import files

import pytest
from PySide6.QtCore import QByteArray
from PySide6.QtSvg import QSvgRenderer

from desk_rain.core.wmo_codes import WMO_DESCRIPTIONS
from desk_rain.gui.icons import UNKNOWN_ICON, icon_name, load_icon_svg

BUNDLED = {path.name.removesuffix(".svg") for path in (files("desk_rain.gui") / "icons").iterdir()
           if path.name.endswith(".svg")}  # fmt: skip


@pytest.mark.parametrize("code", sorted(WMO_DESCRIPTIONS))
@pytest.mark.parametrize("is_day", [True, False], ids=["day", "night"])
def test_every_wmo_code_maps_to_a_bundled_icon(code: int, is_day: bool) -> None:
    name = icon_name(code, is_day)
    assert name != UNKNOWN_ICON
    assert name in BUNDLED


def test_day_and_night_variants() -> None:
    assert (icon_name(0, True), icon_name(0, False)) == ("clear-day", "clear-night")
    assert icon_name(65, True) == icon_name(65, False) == "extreme-rain"  # no sun/moon to show


def test_unknown_code_uses_placeholder() -> None:
    assert icon_name(42, True) == UNKNOWN_ICON


def test_no_unused_icons_are_bundled() -> None:
    used = {icon_name(code, is_day) for code in WMO_DESCRIPTIONS for is_day in (True, False)}
    assert used | {UNKNOWN_ICON} == BUNDLED


@pytest.mark.parametrize("name", sorted(BUNDLED))
def test_every_bundled_icon_renders(qapp, name: str) -> None:
    assert QSvgRenderer(QByteArray(load_icon_svg(name))).isValid()
