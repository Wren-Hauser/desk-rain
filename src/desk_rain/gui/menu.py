"""The card's menu (right-click, and the tray icon) described as data, then built into a QMenu.

The controller decides *what* the menu holds from the current state (``MenuItem`` records);
``fill_menu`` only turns that into Qt actions. So the contents are easy to test and the menu is
always up to date, because it's rebuilt each time it opens.
"""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtWidgets import QMenu


@dataclass(frozen=True, slots=True)
class MenuItem:
    """An action (``on_trigger``), a submenu (``children``), or a separator (neither)."""

    text: str = ""
    on_trigger: Callable[[], None] | None = None
    checked: bool | None = None  # None: not a checkable item
    enabled: bool = True
    shortcut_hint: str = ""  # shown right-aligned, e.g. "F5"
    children: tuple[MenuItem, ...] = ()


SEPARATOR = MenuItem()


def fill_menu(menu: QMenu, items: tuple[MenuItem, ...]) -> None:
    menu.clear()
    for item in items:
        if item.children:
            fill_menu(menu.addMenu(item.text), item.children)
        elif item.on_trigger is None and not item.text:
            menu.addSeparator()
        else:
            text = f"{item.text}\t{item.shortcut_hint}" if item.shortcut_hint else item.text
            action = menu.addAction(text)
            action.setEnabled(item.enabled)
            if item.checked is not None:
                action.setCheckable(True)
                action.setChecked(item.checked)
            if item.on_trigger is not None:
                action.triggered.connect(item.on_trigger)
