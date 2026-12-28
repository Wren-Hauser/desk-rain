"""The animated sky behind the weather card, as pure data and pure geometry. No Qt here.

``scene_for`` turns current conditions into a ``SceneSpec`` (how cloudy, what's falling, how
windy, what time of day). The geometry functions then say where everything is at time ``t``
(seconds). Positions are functions of time, not state stepped frame by frame, so any frame can
be reproduced exactly, frames can be skipped freely, and everything here is easy to test.
"""

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from functools import cache
from types import MappingProxyType

from desk_rain.core.models import CurrentWeather, DailyForecast, Units

type Rgb = tuple[int, int, int]


class Precipitation(StrEnum):
    NONE = "none"
    DRIZZLE = "drizzle"
    RAIN = "rain"
    SLEET = "sleet"  # freezing drizzle/rain: rain streaks mixed with ice pellets
    SNOW = "snow"
    HAIL = "hail"


class DayPhase(StrEnum):
    DAY = "day"
    GOLDEN = "golden"  # around sunrise and sunset
    NIGHT = "night"


@dataclass(frozen=True, slots=True)
class SceneSpec:
    phase: DayPhase
    cloud_cover: float  # 0 (clear) .. 1 (overcast)
    precipitation: Precipitation
    intensity: float  # 0 .. 1, how heavy the precipitation is
    wind: float  # -1 .. 1: on-screen drift, + is rightwards; the size is the strength
    fog: bool = False
    thunder: bool = False


@dataclass(frozen=True, slots=True)
class _Look:
    cloud_cover: float
    precipitation: Precipitation = Precipitation.NONE
    intensity: float = 0.0
    fog: bool = False
    thunder: bool = False


_P = Precipitation
_LOOK_BY_CODE: Mapping[int, _Look] = MappingProxyType(
    {
        0: _Look(0.0),
        1: _Look(0.2),
        2: _Look(0.5),
        3: _Look(0.9),
        45: _Look(0.7, fog=True),
        48: _Look(0.7, fog=True),
        51: _Look(0.7, _P.DRIZZLE, 0.3),
        53: _Look(0.8, _P.DRIZZLE, 0.55),
        55: _Look(0.9, _P.DRIZZLE, 0.8),
        56: _Look(0.8, _P.SLEET, 0.3),
        57: _Look(0.9, _P.SLEET, 0.6),
        61: _Look(0.7, _P.RAIN, 0.35),
        63: _Look(0.85, _P.RAIN, 0.65),
        65: _Look(1.0, _P.RAIN, 1.0),
        66: _Look(0.85, _P.SLEET, 0.5),
        67: _Look(1.0, _P.SLEET, 0.9),
        71: _Look(0.7, _P.SNOW, 0.35),
        73: _Look(0.85, _P.SNOW, 0.65),
        75: _Look(1.0, _P.SNOW, 1.0),
        77: _Look(0.8, _P.SNOW, 0.25),
        80: _Look(0.6, _P.RAIN, 0.45),
        81: _Look(0.75, _P.RAIN, 0.75),
        82: _Look(0.95, _P.RAIN, 1.0),
        85: _Look(0.65, _P.SNOW, 0.5),
        86: _Look(0.9, _P.SNOW, 0.9),
        95: _Look(1.0, _P.RAIN, 0.75, thunder=True),
        96: _Look(1.0, _P.HAIL, 0.6, thunder=True),
        97: _Look(1.0, _P.RAIN, 1.0, thunder=True),
        99: _Look(1.0, _P.HAIL, 1.0, thunder=True),
    }
)

# Shown before the first report arrives: a calm dusk.
IDLE_SCENE = SceneSpec(DayPhase.GOLDEN, 0.3, Precipitation.NONE, 0.0, wind=0.1)

GOLDEN_HOUR = timedelta(minutes=45)
TYPICAL_WIND_SHARE = 0.7  # a day's typical wind, as a share of its maximum
CALM_KMH, GALE_KMH = 8.0, 60.0  # wind speeds mapped to no drift / full drift
_KMH_PER_MPH = 1.609344


def scene_for(current: CurrentWeather, today: DailyForecast | None = None) -> SceneSpec:
    """Pure: the scene for current conditions. ``today`` supplies sunrise/sunset for the
    golden-hour colours; without it, only day and night are told apart."""
    look = _LOOK_BY_CODE.get(current.weather_code, _Look(0.5))
    sunrise, sunset = (today.sunrise, today.sunset) if today else (None, None)
    return SceneSpec(
        phase=day_phase(current.observed_at, sunrise, sunset, is_day=current.is_day),
        cloud_cover=look.cloud_cover,
        precipitation=look.precipitation,
        intensity=look.intensity,
        wind=wind_drift(current.wind_speed, current.wind_direction_degrees, current.units),
        fog=look.fog,
        thunder=look.thunder,
    )


def scene_for_day(day: DailyForecast, units: Units) -> SceneSpec:
    """Pure: the scene for a whole day (a future day in the detail window): its weather in
    daylight, with a typical wind (a day's top speed would overstate it)."""
    look = _LOOK_BY_CODE.get(day.weather_code, _Look(0.5))
    wind = 0.0
    if day.wind_speed_max is not None:
        typical = TYPICAL_WIND_SHARE * day.wind_speed_max
        wind = wind_drift(typical, day.wind_direction_dominant or 270, units)
    return SceneSpec(
        phase=DayPhase.DAY,
        cloud_cover=look.cloud_cover,
        precipitation=look.precipitation,
        intensity=look.intensity,
        wind=wind,
        fog=look.fog,
        thunder=look.thunder,
    )


def day_phase(
    moment: datetime, sunrise: datetime | None, sunset: datetime | None, *, is_day: bool
) -> DayPhase:
    for edge in (sunrise, sunset):
        if edge is not None and abs(moment - edge) <= GOLDEN_HOUR:
            return DayPhase.GOLDEN
    return DayPhase.DAY if is_day else DayPhase.NIGHT


def wind_drift(speed: float, direction_degrees: int, units: Units) -> float:
    """Signed on-screen drift in -1..1. The screen is treated as a view facing north, so wind
    *from* the west (270°) blows things rightwards. Winds straight from the north or south
    still drift a little, so strong wind always shows."""
    kmh = speed * _KMH_PER_MPH if units is Units.IMPERIAL else speed
    strength = min(1.0, max(0.0, (kmh - CALM_KMH) / (GALE_KMH - CALM_KMH)))
    sideways = -math.sin(math.radians(direction_degrees))
    return math.copysign(strength, sideways or 1.0)


# --- Colours ------------------------------------------------------------------------------------

# (top, bottom) of the sky gradient: clear, then fully overcast.
_CLEAR_SKY: Mapping[DayPhase, tuple[Rgb, Rgb]] = MappingProxyType(
    {
        DayPhase.DAY: ((47, 111, 204), (136, 190, 245)),
        DayPhase.GOLDEN: ((52, 63, 128), (245, 160, 110)),
        DayPhase.NIGHT: ((8, 14, 36), (34, 50, 92)),
    }
)
_OVERCAST_SKY: Mapping[DayPhase, tuple[Rgb, Rgb]] = MappingProxyType(
    {
        DayPhase.DAY: ((96, 110, 128), (160, 170, 182)),
        DayPhase.GOLDEN: ((78, 78, 98), (150, 128, 124)),
        DayPhase.NIGHT: ((22, 25, 34), (48, 53, 64)),
    }
)
_FOG: Rgb = (178, 184, 190)


def sky_gradient(spec: SceneSpec) -> tuple[Rgb, Rgb]:
    """Pure: (top, bottom) colours. Clouds grey the sky; storms darken it; fog washes it out."""
    grey = spec.cloud_cover * 0.85 + (0.15 if spec.precipitation is not _P.NONE else 0.0)
    darken = 0.65 if spec.thunder else 1.0 - 0.15 * spec.intensity
    colours = []
    for clear, overcast in zip(_CLEAR_SKY[spec.phase], _OVERCAST_SKY[spec.phase], strict=True):
        colour = _scale(_mix(clear, overcast, min(1.0, grey)), darken)
        if spec.fog:
            colour = _mix(colour, _scale(_FOG, 0.35 if spec.phase is DayPhase.NIGHT else 1.0), 0.5)
        colours.append(colour)
    return colours[0], colours[1]


def cloud_colour(spec: SceneSpec) -> Rgb:
    base = {
        DayPhase.DAY: (245, 247, 250),
        DayPhase.GOLDEN: (250, 214, 196),
        DayPhase.NIGHT: (96, 104, 124),
    }
    heavy = 0.55 if spec.thunder else 0.25 * spec.intensity + 0.2 * spec.cloud_cover
    return _scale(base[spec.phase], 1.0 - heavy)


_BACKDROP_BASE: Rgb = (14, 20, 30)


def backdrop_colour(spec: SceneSpec) -> Rgb:
    """Pure: a deep background for content under the sky: dark enough for white text, but
    tinted by the sky so the whole window feels like the weather."""
    _, bottom = sky_gradient(spec)
    return _mix(_scale(bottom, 0.5), _BACKDROP_BASE, 0.7)


def blend(a: Rgb, b: Rgb, amount: float) -> Rgb:
    """Pure: ``a`` blended ``amount`` (0..1) of the way to ``b``."""
    return _mix(a, b, amount)


def _mix(a: Rgb, b: Rgb, amount: float) -> Rgb:
    return (
        round(a[0] + (b[0] - a[0]) * amount),
        round(a[1] + (b[1] - a[1]) * amount),
        round(a[2] + (b[2] - a[2]) * amount),
    )


def _scale(colour: Rgb, factor: float) -> Rgb:
    return (round(colour[0] * factor), round(colour[1] * factor), round(colour[2] * factor))


# --- Geometry -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Seed:
    """Fixed random traits of one particle, cloud or star: start position (0..1), speed
    factor (0..1) and phase (radians)."""

    x: float
    y: float
    speed: float
    phase: float


@cache
def seeds(count: int, salt: int) -> tuple[Seed, ...]:
    """Deterministic: the same count and salt always give the same seeds."""
    rng = random.Random(salt)
    return tuple(
        Seed(rng.random(), rng.random(), rng.random(), rng.random() * math.tau)
        for _ in range(count)
    )


MAX_PARTICLES = 220
REFERENCE_ASPECT = 320 / 220  # the card's shape, which the scene's densities were tuned for
MAX_WIDTHS = 4


CARD_AREA = 320 * 220
MAX_DENSITY = 4  # particles per sky, as a multiple of the card's; bounds the cost per frame


def widths(width: float, height: float) -> float:
    """Pure: how many card-shaped skies fit side by side (1 for the card itself). A wider sky
    gets proportionally more clouds and gusts, at the card's sizes."""
    return min(float(MAX_WIDTHS), max(1.0, width / (height * REFERENCE_ASPECT)))


def density(width: float, height: float) -> float:
    """Pure: how many cards' worth of area the sky covers (1 for the card itself). Rain, snow
    and stars scale with it, so a big sky is as busy as the card."""
    return min(float(MAX_DENSITY), max(1.0, width * height / CARD_AREA))


def particle_count(spec: SceneSpec) -> int:
    base, extra = {
        _P.NONE: (0, 0),
        _P.DRIZZLE: (40, 70),
        _P.RAIN: (45, 165),
        _P.SLEET: (40, 100),
        _P.SNOW: (30, 110),
        _P.HAIL: (30, 60),
    }[spec.precipitation]
    return min(MAX_PARTICLES, round(base + extra * spec.intensity))


@dataclass(frozen=True, slots=True)
class Streak:
    """A falling line (rain, drizzle): from (x1, y1) to (x2, y2)."""

    x1: float
    y1: float
    x2: float
    y2: float
    alpha: float


@dataclass(frozen=True, slots=True)
class Flake:
    """A falling dot (snow, ice pellets, hail)."""

    x: float
    y: float
    radius: float
    alpha: float


def _wrap(start: float, travelled: float, span: float, margin: float) -> float:
    """Position along an axis that wraps, entering again ``margin`` before the edge."""
    return (start * (span + 2 * margin) + travelled) % (span + 2 * margin) - margin


def streaks(spec: SceneSpec, t: float, width: float, height: float) -> list[Streak]:
    if spec.precipitation not in (_P.RAIN, _P.DRIZZLE, _P.SLEET):
        return []
    drizzle = spec.precipitation is _P.DRIZZLE
    count = round(particle_count(spec) * density(width, height))
    if spec.precipitation is _P.SLEET:
        count //= 2  # the other half are ice pellets, see flakes()
    # Horizontal movement per unit fallen: always a slight lean, more with wind, its way.
    slant = math.copysign(0.08, spec.wind) + 0.6 * spec.wind
    result = []
    # One big pool: seeds are drawn in sequence, so the card's first ones never change.
    for seed in seeds(MAX_PARTICLES * MAX_DENSITY, salt=1)[:count]:
        speed = (380 if drizzle else 560 + 260 * spec.intensity) * (0.75 + 0.5 * seed.speed)
        length = (7 if drizzle else 12 + 14 * spec.intensity) * (0.7 + 0.6 * seed.speed)
        y = _wrap(seed.y, speed * t, height, length)
        x = _wrap(seed.x, speed * slant * t, width, 40)
        alpha = (0.25 if drizzle else 0.35) + 0.3 * seed.speed  # nearer drops: faster, brighter
        result.append(Streak(x, y, x - slant * length, y - length, alpha))
    return result


def flakes(spec: SceneSpec, t: float, width: float, height: float) -> list[Flake]:
    if spec.precipitation not in (_P.SNOW, _P.HAIL, _P.SLEET):
        return []
    count = round(particle_count(spec) * density(width, height))
    pool = seeds(MAX_PARTICLES * MAX_DENSITY, salt=2)
    result = []
    if spec.precipitation is _P.SNOW:
        for seed in pool[:count]:
            fall = 28 + 46 * seed.speed + 20 * spec.intensity
            y = _wrap(seed.y, fall * t, height, 6)
            sway = 9 * math.sin(t * (0.9 + seed.speed) + seed.phase)
            x = _wrap(seed.x, 55 * spec.wind * t, width, 12) + sway
            result.append(Flake(x, y, 1.0 + 1.8 * seed.speed, 0.55 + 0.4 * seed.speed))
    else:  # hail and sleet pellets: small, fast, bright
        count = count // 2 if spec.precipitation is _P.SLEET else count
        for seed in pool[:count]:
            fall = 330 + 200 * seed.speed
            y = _wrap(seed.y, fall * t, height, 4)
            x = _wrap(seed.x, 160 * spec.wind * t, width, 12)
            result.append(Flake(x, y, 1.3 + 1.2 * seed.speed, 0.75))
    return result


@dataclass(frozen=True, slots=True)
class Cloud:
    """A soft cloud centred on (x, y); ``scale`` is its half-width in pixels."""

    x: float
    y: float
    scale: float
    alpha: float
    phase: float  # varies the puff layout between clouds


def clouds(spec: SceneSpec, t: float, width: float, height: float) -> list[Cloud]:
    across = widths(width, height)
    count = round((1 + 6 * spec.cloud_cover) * across) if spec.cloud_cover > 0.05 else 0
    drift = (5 + 32 * abs(spec.wind)) * (1 if spec.wind >= 0 else -1)
    card_width = width / across  # clouds keep the card's size on a wider sky
    result = []
    for index, seed in enumerate(seeds(8 * MAX_WIDTHS, salt=3)[:count]):
        scale = card_width * (0.16 + 0.12 * seed.speed) * (0.8 + 0.4 * spec.cloud_cover)
        # Farther (smaller) clouds drift more slowly, for a little parallax.
        x = _wrap(seed.x, drift * (0.6 + 0.6 * seed.speed) * t, width, scale * 1.6)
        y = height * (0.06 + 0.34 * seed.y) + 3 * math.sin(t * 0.2 + seed.phase)
        # A full overcast sky needs denser clouds; scattered ones stay light.
        alpha = 0.35 + 0.45 * spec.cloud_cover - 0.04 * (index % 8)
        result.append(Cloud(x, y, scale, max(0.15, alpha), seed.phase))
    return result


@dataclass(frozen=True, slots=True)
class Gust:
    """A wind streak: a thin curve starting at (x, y), ``length`` long, curving by ``bend``."""

    x: float
    y: float
    length: float
    bend: float
    alpha: float


def gusts(spec: SceneSpec, t: float, width: float, height: float) -> list[Gust]:
    strength = abs(spec.wind)
    if strength < 0.3:
        return []
    count = round((2 + 7 * strength) * widths(width, height))
    direction = 1 if spec.wind > 0 else -1
    result = []
    for seed in seeds(10 * MAX_WIDTHS, salt=4)[:count]:
        speed = (180 + 240 * strength) * (0.7 + 0.6 * seed.speed)
        length = 40 + 70 * seed.speed
        x = _wrap(seed.x, speed * t, width, length * 2)
        x = x if direction > 0 else width - x
        y = height * (0.2 + 0.7 * seed.y) + 6 * math.sin(t * 1.5 + seed.phase)
        # Fade in and out along the way, so streaks appear from nowhere rather than the edges.
        fade = math.sin(math.pi * min(1.0, max(0.0, (x + length * 2) / (width + length * 4))))
        result.append(Gust(x, y, length * direction, 6 * math.sin(seed.phase), 0.5 * fade))
    return result


@dataclass(frozen=True, slots=True)
class Star:
    x: float
    y: float
    radius: float
    alpha: float


def stars(spec: SceneSpec, t: float, width: float, height: float) -> list[Star]:
    visible = 1.0 - spec.cloud_cover
    if spec.phase is not DayPhase.NIGHT or visible < 0.25 or spec.fog:
        return []
    return [
        Star(
            seed.x * width,
            seed.y * height * 0.75,
            0.6 + 0.9 * seed.speed,
            visible * (0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * (0.8 + seed.speed) + seed.phase))),
        )
        for seed in seeds(45 * MAX_DENSITY, salt=5)[: round(45 * density(width, height))]
    ]


FLASH_PERIOD = 7.0  # seconds; one lightning strike somewhere in each period


def lightning(spec: SceneSpec, t: float) -> tuple[float, int]:
    """Pure: (flash brightness 0..1, strike number) at time ``t``. The strike number seeds the
    bolt's shape, so the same strike always looks the same."""
    if not spec.thunder:
        return 0.0, 0
    strike = math.floor(t / FLASH_PERIOD)
    strike_at = strike * FLASH_PERIOD + 1.0 + 4.5 * random.Random(strike).random()
    since = t - strike_at
    # A bright flash, then a weaker flicker: how lightning tends to look.
    brightness = math.exp(-((since / 0.07) ** 2)) + 0.6 * math.exp(-(((since - 0.2) / 0.05) ** 2))
    return min(1.0, brightness), strike


def bolt(strike: int, width: float, height: float) -> list[tuple[float, float]]:
    """Pure: a jagged bolt from the clouds down, as points."""
    rng = random.Random(strike * 7919)
    x, y = width * (0.2 + 0.6 * rng.random()), height * 0.12
    points = [(x, y)]
    while y < height * 0.92:
        x += rng.uniform(-14, 14)
        y += rng.uniform(10, 22)
        points.append((x, y))
    return points


@dataclass(frozen=True, slots=True)
class FogBand:
    y: float
    x_offset: float
    alpha: float


def fog_bands(spec: SceneSpec, t: float, width: float, height: float) -> list[FogBand]:
    if not spec.fog:
        return []
    return [
        FogBand(
            height * (0.3 + 0.18 * index),
            width * 0.25 * math.sin(t * (0.07 + 0.03 * index) + index * 1.7),
            0.22 + 0.06 * index,
        )
        for index in range(4)
    ]


def sun_position(spec: SceneSpec, width: float, height: float) -> tuple[float, float]:
    """Where the sun or moon sits: high in the day, low at golden hour."""
    low = spec.phase is DayPhase.GOLDEN
    return width * 0.8, height * (0.42 if low else 0.2)


def sun_visibility(spec: SceneSpec) -> float:
    """0 (hidden) .. 1 (clear): how much the sun or moon shows through the clouds."""
    if spec.fog:
        return 0.25
    return max(0.0, 1.0 - spec.cloud_cover * 1.15) if spec.cloud_cover < 0.85 else 0.0
