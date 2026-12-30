"""The cloud panel's sky as pure data and geometry: real cloud cover by height, hour by hour.
No Qt here, like ``scene``.

``clouds_view`` turns a day's forecast into one ``CloudHour`` per hour. A *position* is a point
on that timeline, in hours from its start (13.5 is between the 14th and 15th), and
``moment_at`` blends the two hours around it, for ``scene.clouds`` to place.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from desk_rain.core.formatting import format_hour
from desk_rain.core.models import DailyForecast, HourlyForecast, Units
from desk_rain.gui.scene import CloudLayers, SceneSpec, cloud_layers, scene_for_hour

MIDDAY = 12.0  # where a day other than today starts


@dataclass(frozen=True, slots=True)
class CloudHour:
    label: str  # "3 PM"
    scene: SceneSpec  # everything but the clouds: light, rain, wind
    cover: float  # 0..1, all layers together
    layers: CloudLayers
    cover_text: str  # "62% cloud"
    layers_text: str  # "High 10%  ·  Mid 25%  ·  Low 40%", or "" when not known


@dataclass(frozen=True, slots=True)
class CloudsView:
    hours: tuple[CloudHour, ...] = ()
    start: float = 0.0  # the position shown until the user scrubs: now, or midday
    is_today: bool = False


@dataclass(frozen=True, slots=True)
class CloudMoment:
    """The sky at one position: ``blend`` (0..1) of the way from one hour to the next."""

    before: CloudHour
    after: CloudHour
    blend: float
    layers: CloudLayers
    wind: float  # as in ``SceneSpec``


def clouds_view(
    hours: Sequence[HourlyForecast], day: DailyForecast, units: Units, now: datetime | None
) -> CloudsView:
    """Pure: ``now`` is the current time when ``day`` is today, else None."""
    if not hours:
        return CloudsView()
    start = MIDDAY if now is None else (now - hours[0].time).total_seconds() / 3600
    return CloudsView(
        hours=tuple(_cloud_hour(hour, day, units) for hour in hours),
        start=clamp_position(start, len(hours)),
        is_today=now is not None,
    )


def _cloud_hour(hour: HourlyForecast, day: DailyForecast, units: Units) -> CloudHour:
    spec = scene_for_hour(hour, day, units)
    cover = hour.cloud_cover / 100 if hour.cloud_cover is not None else spec.cloud_cover
    low, mid, high = hour.cloud_cover_low, hour.cloud_cover_mid, hour.cloud_cover_high
    known = low is not None and mid is not None and high is not None
    return CloudHour(
        label=format_hour(hour.time),
        scene=spec,
        cover=cover,
        layers=cloud_layers(spec),
        cover_text=f"{round(cover * 100)}% cloud",
        layers_text=f"High {high}%  ·  Mid {mid}%  ·  Low {low}%" if known else "",
    )


def clamp_position(position: float, hour_count: int) -> float:
    return min(max(0.0, position), float(max(0, hour_count - 1)))


def moment_at(hours: Sequence[CloudHour], position: float) -> CloudMoment:
    """Pure: the sky at ``position``, between the hours either side. ``hours`` isn't empty."""
    position = clamp_position(position, len(hours))
    index = math.floor(position)
    before, after = hours[index], hours[min(index + 1, len(hours) - 1)]
    blend = position - index

    def between(a: float, b: float) -> float:
        return a + (b - a) * blend

    return CloudMoment(
        before=before,
        after=after,
        blend=blend,
        layers=CloudLayers(
            low=between(before.layers.low, after.layers.low),
            mid=between(before.layers.mid, after.layers.mid),
            high=between(before.layers.high, after.layers.high),
        ),
        wind=between(before.scene.wind, after.scene.wind),
    )


def nearest_hour(moment: CloudMoment) -> CloudHour:
    return moment.after if moment.blend >= 0.5 else moment.before
