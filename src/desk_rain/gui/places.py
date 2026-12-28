"""Which places the detail window's place picker offers, and what each choice does. Pure: the
controller turns a ``PlaceChoice`` into an action, and the window just lists the labels."""

from dataclasses import dataclass
from enum import StrEnum

from desk_rain.core.models import Location, location_display_name


class PlaceAction(StrEnum):
    SHOW = "show"  # show ``place`` (None: the default location)
    SEARCH = "search"
    SAVE = "save"  # save the place on show
    REMOVE = "remove"  # forget the place on show


@dataclass(frozen=True, slots=True)
class PlaceChoice:
    label: str | None  # None: a separator
    action: PlaceAction | None = None
    place: Location | None = None


SEPARATOR = PlaceChoice(None)


def same_place(a: Location | None, b: Location | None) -> bool:
    """Pure: whether two locations are the same place (coordinates to ~10 m)."""
    if a is None or b is None:
        return a is b
    return (round(a.latitude, 4), round(a.longitude, 4)) == (
        round(b.latitude, 4),
        round(b.longitude, 4),
    )


def place_choices(
    saved: tuple[Location, ...],
    showing: Location | None,
    home: Location | None,
) -> tuple[tuple[PlaceChoice, ...], int]:
    """Pure: the picker's choices, and the position of the one on show.

    ``showing`` is the place picked by search or from saved places (None: the default
    location); ``home`` is where the default location turned out to be, once known.
    """
    home_label = "My location" + (f" · {location_display_name(home)}" if home else "")
    choices = [PlaceChoice(home_label, PlaceAction.SHOW, None)]
    choices += [PlaceChoice(location_display_name(p), PlaceAction.SHOW, p) for p in saved]
    is_saved = showing is not None and any(same_place(showing, p) for p in saved)
    if showing is not None and not is_saved:
        choices.append(PlaceChoice(location_display_name(showing), PlaceAction.SHOW, showing))
    current = next(
        index for index, choice in enumerate(choices) if same_place(choice.place, showing)
    )

    choices += [SEPARATOR, PlaceChoice("Search for a place…", PlaceAction.SEARCH)]
    if showing is not None:
        name = location_display_name(showing)
        choices.append(
            PlaceChoice(f"Remove {name} from places", PlaceAction.REMOVE)
            if is_saved
            else PlaceChoice(f"Save {name} to places", PlaceAction.SAVE)
        )
    return tuple(choices), current
