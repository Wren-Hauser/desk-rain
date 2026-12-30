from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from desk_rain.core.models import CurrentWeather, DailyForecast, HourlyForecast, Units
from desk_rain.core.wmo_codes import WMO_DESCRIPTIONS
from desk_rain.gui import scene
from desk_rain.gui.scene import CloudLayers, DayPhase, Precipitation, SceneSpec

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=timezone(timedelta(hours=-7)))
CURRENT = CurrentWeather(NOON, 41.0, 36.0, 48, 0.0, 2, 3.0, 315, True, Units.IMPERIAL)
TODAY = DailyForecast(
    NOON.date(), 2, 48, 22, 10, NOON.replace(hour=7, minute=15), NOON.replace(hour=16, minute=45)
)
WIDTH, HEIGHT = 320, 220


@pytest.mark.parametrize(
    ("code", "precipitation", "thunder", "fog"),
    [
        (0, Precipitation.NONE, False, False),
        (45, Precipitation.NONE, False, True),
        (55, Precipitation.DRIZZLE, False, False),
        (63, Precipitation.RAIN, False, False),
        (66, Precipitation.SLEET, False, False),
        (73, Precipitation.SNOW, False, False),
        (95, Precipitation.RAIN, True, False),
        (99, Precipitation.HAIL, True, False),
    ],
)
def test_conditions_choose_what_falls(code, precipitation, thunder, fog) -> None:
    spec = scene.scene_for(replace(CURRENT, weather_code=code), TODAY)
    assert (spec.precipitation, spec.thunder, spec.fog) == (precipitation, thunder, fog)


def test_every_wmo_code_has_a_look_and_heavier_means_more() -> None:
    clear_codes = {
        code for code in WMO_DESCRIPTIONS
        if scene.scene_for(replace(CURRENT, weather_code=code)).cloud_cover == 0
    }  # fmt: skip
    assert clear_codes == {0}  # every other code has its own look, not the fallback
    light, heavy = (scene.scene_for(replace(CURRENT, weather_code=c)) for c in (61, 65))
    assert scene.particle_count(light) < scene.particle_count(heavy)


@pytest.mark.parametrize(
    ("moment", "is_day", "expected"),
    [
        (NOON, True, DayPhase.DAY),
        (NOON.replace(hour=7, minute=30), True, DayPhase.GOLDEN),  # 15 min after sunrise
        (NOON.replace(hour=17, minute=20), False, DayPhase.GOLDEN),  # 35 min after sunset
        (NOON.replace(hour=22), False, DayPhase.NIGHT),
    ],
)
def test_day_phase(moment, is_day, expected) -> None:
    assert scene.day_phase(moment, TODAY.sunrise, TODAY.sunset, is_day=is_day) is expected


def test_polar_night_has_no_golden_hour() -> None:
    assert scene.day_phase(NOON, None, None, is_day=False) is DayPhase.NIGHT


@pytest.mark.parametrize(
    ("speed", "direction", "units", "expected"),
    [
        (3, 270, Units.IMPERIAL, 0.0),  # calm
        (40, 270, Units.IMPERIAL, 1.0),  # gale from the west blows rightwards
        (64.4, 90, Units.METRIC, -1.0),  # from the east: leftwards
        (34, 90, Units.METRIC, -0.5),  # half strength
        (34, 0, Units.METRIC, 0.5),  # from the north: still drifts, so wind always shows
    ],
)
def test_wind_drift(speed, direction, units, expected) -> None:
    assert scene.wind_drift(speed, direction, units) == pytest.approx(expected)


def test_clouds_grey_the_sky_and_storms_darken_it() -> None:
    clear = SceneSpec(DayPhase.DAY, 0.0, Precipitation.NONE, 0, 0)
    overcast = replace(clear, cloud_cover=1.0)
    storm = replace(overcast, precipitation=Precipitation.RAIN, intensity=1, thunder=True)

    def saturation(rgb):
        return max(rgb) - min(rgb)

    def brightness(rgb):
        return sum(rgb)

    assert saturation(scene.sky_gradient(overcast)[0]) < saturation(scene.sky_gradient(clear)[0])
    assert brightness(scene.sky_gradient(storm)[0]) < brightness(scene.sky_gradient(overcast)[0])


def test_geometry_is_a_pure_function_of_time() -> None:
    rain = SceneSpec(DayPhase.DAY, 0.9, Precipitation.RAIN, 0.8, 0.5, thunder=True)
    assert scene.streaks(rain, 3.2, WIDTH, HEIGHT) == scene.streaks(rain, 3.2, WIDTH, HEIGHT)
    assert scene.streaks(rain, 3.2, WIDTH, HEIGHT) != scene.streaks(rain, 3.3, WIDTH, HEIGHT)
    assert scene.lightning(rain, 9.0) == scene.lightning(rain, 9.0)


@pytest.mark.parametrize("t", [0.0, 1.7, 59.3, 3600.0])
def test_particles_stay_near_the_card(t: float) -> None:
    for spec in (
        SceneSpec(DayPhase.DAY, 1, Precipitation.RAIN, 1, 1.0),
        SceneSpec(DayPhase.NIGHT, 1, Precipitation.SNOW, 1, -1.0),
        SceneSpec(DayPhase.DAY, 1, Precipitation.HAIL, 1, 0.3),
    ):
        for streak in scene.streaks(spec, t, WIDTH, HEIGHT):
            assert -60 <= streak.x1 <= WIDTH + 60 and -40 <= streak.y1 <= HEIGHT + 40
        for flake in scene.flakes(spec, t, WIDTH, HEIGHT):
            assert -30 <= flake.x <= WIDTH + 30 and -10 <= flake.y <= HEIGHT + 10


def test_rain_leans_with_the_wind() -> None:
    def lean(wind: float) -> float:
        spec = SceneSpec(DayPhase.DAY, 1, Precipitation.RAIN, 1, wind)
        return sum(s.x1 - s.x2 for s in scene.streaks(spec, 1.0, WIDTH, HEIGHT))

    assert lean(0.8) > 0 > lean(-0.8)


def test_what_shows_depends_on_the_weather() -> None:
    calm_clear_night = SceneSpec(DayPhase.NIGHT, 0.0, Precipitation.NONE, 0, 0.0)
    assert scene.stars(calm_clear_night, 1, WIDTH, HEIGHT)
    assert not scene.stars(replace(calm_clear_night, phase=DayPhase.DAY), 1, WIDTH, HEIGHT)
    assert not scene.clouds(scene.cloud_layers(calm_clear_night), 1, WIDTH, HEIGHT)
    assert not scene.gusts(calm_clear_night, 1, WIDTH, HEIGHT)
    assert scene.gusts(replace(calm_clear_night, wind=0.9), 1, WIDTH, HEIGHT)
    assert scene.fog_bands(replace(calm_clear_night, fog=True), 1, WIDTH, HEIGHT)
    assert scene.sun_visibility(replace(calm_clear_night, cloud_cover=1.0)) == 0


def test_lightning_strikes_once_per_period_and_only_in_storms() -> None:
    storm = SceneSpec(DayPhase.DAY, 1, Precipitation.RAIN, 1, 0, thunder=True)
    samples = [scene.lightning(storm, step / 50) for step in range(int(scene.FLASH_PERIOD * 50))]
    assert max(brightness for brightness, _ in samples) > 0.9
    assert sum(1 for brightness, _ in samples if brightness > 0.5) < 25  # a flash, not a glow
    assert scene.lightning(replace(storm, thunder=False), 3.0) == (0.0, 0)
    assert scene.bolt(4, WIDTH, HEIGHT) == scene.bolt(4, WIDTH, HEIGHT)


# --- Wider skies (the detail window's banner) ---------------------------------------------------

RAIN = SceneSpec(DayPhase.DAY, 0.9, Precipitation.RAIN, 1.0, 0.0)


def test_the_card_counts_as_one_sky_wide() -> None:
    assert scene.widths(320, 220) == 1.0
    assert scene.widths(100, 220) == 1.0  # narrower never thins things out
    assert scene.widths(10_000, 100) == scene.MAX_WIDTHS


def test_a_wide_sky_is_as_busy_as_the_card() -> None:
    card = scene.streaks(RAIN, 1.0, 320, 220)
    wide = scene.streaks(RAIN, 1.0, 960, 220)

    assert len(wide) == pytest.approx(3 * len(card), abs=1)
    assert wide[: len(card)] != card  # same seeds, spread over a wider span
    assert all(-40 <= streak.x1 <= 1000 for streak in wide)


def test_clouds_keep_the_card_size_on_a_wide_sky() -> None:
    overcast = CloudLayers(1.0, 1.0, 1.0)
    card = scene.clouds(overcast, 0, 320, 220)
    wide = scene.clouds(overcast, 0, 960, 220)

    assert len(wide) == 3 * len(card)
    assert max(cloud.scale for cloud in wide) <= max(cloud.scale for cloud in card) * 1.05


def test_real_cloud_cover_beats_the_weather_code() -> None:
    cloudy = replace(CURRENT, weather_code=3)
    cirrus = replace(cloudy, cloud_cover=100, cloud_cover_low=0, cloud_cover_mid=0,
                     cloud_cover_high=100)  # fmt: skip

    spec = scene.scene_for(cirrus)
    assert spec.layers == CloudLayers(high=1.0)
    assert scene.sun_visibility(spec) > 0.4  # overcast by the code, but the sun shines through
    # Without heights, the total is drawn as low cloud; without either, the code decides.
    total_only = scene.scene_for(replace(cloudy, cloud_cover=30))
    assert scene.cloud_layers(total_only) == CloudLayers(low=0.3)
    assert scene.scene_for(cloudy).cloud_cover == 0.9


def test_a_day_averages_its_daylight_clouds() -> None:
    def hour(at: int, low: int) -> HourlyForecast:
        return HourlyForecast(NOON.replace(hour=at), 40, 0, 2, 5, cloud_cover=low,
                              cloud_cover_low=low, cloud_cover_mid=0, cloud_cover_high=0)  # fmt: skip

    hours = [hour(2, 100), hour(10, 20), hour(14, 40), hour(22, 100)]  # nights don't count
    assert scene.scene_for_day(TODAY, Units.IMPERIAL, hours).layers.low == pytest.approx(0.3)
    assert scene.scene_for_day(TODAY, Units.IMPERIAL).layers is None


def test_reach_keeps_clouds_to_the_top_of_the_sky() -> None:
    layers = CloudLayers(1.0, 1.0, 1.0)
    assert max(cloud.y for cloud in scene.clouds(layers, 0, 320, 220, reach=0.5)) < 110


def test_a_future_day_is_drawn_in_daylight() -> None:
    snowy = replace(TODAY, weather_code=73, wind_speed_max=40.0, wind_direction_dominant=270)

    spec = scene.scene_for_day(snowy, Units.IMPERIAL)

    assert (spec.phase, spec.precipitation) == (DayPhase.DAY, Precipitation.SNOW)
    assert spec.wind > 0  # from the west: drifts right
    assert scene.scene_for_day(replace(TODAY, wind_speed_max=None), Units.IMPERIAL).wind == 0


def test_backdrop_is_dark_and_follows_the_sky() -> None:
    day = scene.backdrop_colour(SceneSpec(DayPhase.DAY, 0, Precipitation.NONE, 0, 0))
    night = scene.backdrop_colour(SceneSpec(DayPhase.NIGHT, 0, Precipitation.NONE, 0, 0))

    assert max(day) < 110 and max(night) < 110  # white text stays readable
    assert day != night
