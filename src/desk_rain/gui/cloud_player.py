"""Moving through the cloud panel's day: scrubbing, playing, and the clouds' drift. All pure:
each function takes a ``CloudPlayer`` and returns the next one; ``detail_animation`` holds it.
"""

from dataclasses import dataclass, replace

from desk_rain.gui.cloud_scene import CloudsView, clamp_position, moment_at
from desk_rain.gui.scene import drift_speed

PLAY_HOURS_PER_SECOND = 2.0  # a whole day in about 12 seconds
SNAP_TO_NOW_HOURS = 0.4  # scrubbing this close to now goes back to following it
HOUR_OF_DRIFT = 2.0  # each hour scrubbed past moves the clouds like this many seconds of wind


@dataclass(frozen=True, slots=True)
class CloudPlayer:
    position: float | None = None  # None until the user moves it: follow the view's start
    playing: bool = False
    scrubbing: bool = False
    travel: float = 0.0  # pixels the low clouds have drifted so far


def shown_position(player: CloudPlayer, view: CloudsView) -> float:
    position = view.start if player.position is None else player.position
    return clamp_position(position, len(view.hours))


def advance(
    player: CloudPlayer, view: CloudsView, seconds: float, *, animated: bool = True
) -> CloudPlayer:
    """Pure: the player ``seconds`` later. With animations off the clouds hold still, but
    playing still works: the user asked for it."""
    if not view.hours:
        return player
    before = shown_position(player, view)
    if player.playing and not player.scrubbing:
        end = len(view.hours) - 1
        position = min(end, before + seconds * PLAY_HOURS_PER_SECOND)
        player = replace(player, position=position, playing=position < end)
    return _drifted(player, view, before, seconds if animated else 0.0)


def scrub_to(player: CloudPlayer, view: CloudsView, position: float) -> CloudPlayer:
    """Pure: move to ``position``, sweeping the clouds along the way the wind blew."""
    before = shown_position(player, view)
    position = clamp_position(position, len(view.hours))
    near_now = view.is_today and abs(position - view.start) <= SNAP_TO_NOW_HOURS
    moved = replace(player, position=None if near_now else position, scrubbing=True, playing=False)
    return _drifted(moved, view, before, 0.0)


def toggle_playing(player: CloudPlayer, view: CloudsView) -> CloudPlayer:
    """Pure: play or pause. Playing from the end starts the day over."""
    if player.playing or len(view.hours) < 2:
        return replace(player, playing=False)
    position = shown_position(player, view)
    return replace(
        player, playing=True, position=0.0 if position >= len(view.hours) - 1 else position
    )


def _drifted(player: CloudPlayer, view: CloudsView, before: float, seconds: float) -> CloudPlayer:
    position = shown_position(player, view)
    speed = drift_speed(moment_at(view.hours, position).wind)
    return replace(
        player, travel=player.travel + speed * (seconds + HOUR_OF_DRIFT * (position - before))
    )


# --- The timeline -------------------------------------------------------------------------------


def position_at(x: float, left: float, width: float, hour_count: int) -> float:
    """Pure: the position under ``x`` on a track of ``hour_count`` equal cells."""
    return clamp_position((x - left) / width * hour_count - 0.5, hour_count)


def track_x(position: float, left: float, width: float, hour_count: int) -> float:
    """Pure: where ``position`` sits on the track; the inverse of ``position_at``."""
    return left + (position + 0.5) / hour_count * width
