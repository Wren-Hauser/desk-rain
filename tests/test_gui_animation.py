from dataclasses import replace

import pytest

from desk_rain.gui import main_window as card
from desk_rain.gui.animation import (
    CALM_FRAME_MS,
    FRAME_MS,
    frame_interval,
    next_hover,
    start_animation,
)
from desk_rain.gui.scene import DayPhase, Precipitation, SceneSpec
from desk_rain.gui.view_model import ViewState, to_view_model

CALM = SceneSpec(DayPhase.DAY, 0.5, Precipitation.NONE, 0, 0.1)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (CALM, CALM_FRAME_MS),
        (replace(CALM, precipitation=Precipitation.SNOW, intensity=0.3), FRAME_MS),
        (replace(CALM, wind=-0.6), FRAME_MS),
        (replace(CALM, thunder=True), FRAME_MS),
    ],
)
def test_fast_motion_gets_more_frames(spec, expected) -> None:
    assert frame_interval(spec) == expected


def test_hover_eases_in_and_jumps_without_animations() -> None:
    first = next_hover(0.0, 1.0, 0.033, animated=True)
    assert 0 < first < 1
    assert next_hover(first, 1.0, 0.033, animated=True) > first
    assert next_hover(0.0, 1.0, 10.0, animated=True) == 1.0  # never overshoots
    assert next_hover(0.3, 0.0, 0.033, animated=False) == 0.0


def test_hovering_cross_fades_to_the_details(qtbot) -> None:
    widgets = card.build_main_window()
    qtbot.addWidget(widgets.window)
    widgets.window.show()
    wanted = [False]
    animator = start_animation(
        widgets, to_view_model(ViewState()), details_wanted=lambda: wanted[0]
    )

    wanted[0] = True
    qtbot.waitUntil(lambda: animator.state().hover > 0.99, timeout=2000)
    wanted[0] = False
    qtbot.waitUntil(lambda: animator.state().hover < 0.01, timeout=2000)


def test_still_mode_redraws_only_on_change(qtbot) -> None:
    widgets = card.build_main_window()
    qtbot.addWidget(widgets.window)
    widgets.window.show()
    animator = start_animation(widgets, to_view_model(ViewState()), details_wanted=lambda: False)
    animator.set_animated(False)
    qtbot.waitUntil(lambda: not animator.state().dirty, timeout=2000)

    first_frame = widgets.canvas.pixmap().cacheKey()
    qtbot.wait(250)
    assert widgets.canvas.pixmap().cacheKey() == first_frame  # nothing changed, nothing drawn

    animator.show(to_view_model(ViewState(error="Offline.")))
    qtbot.waitUntil(lambda: widgets.canvas.pixmap().cacheKey() != first_frame, timeout=2000)


def test_drag_keeps_the_grabbed_spot_under_the_pointer() -> None:
    assert card.drag_target((500, 400), (30, 20)) == (470, 380)


def test_pressing_and_moving_drags_the_card(qtbot, monkeypatch) -> None:
    widgets = card.build_main_window()
    qtbot.addWidget(widgets.window)
    widgets.window.move(100, 100)
    widgets.window.show()
    pointer = [(130, 120)]  # grabbed 30, 20 from the card's corner
    monkeypatch.setattr(card, "pointer_position", lambda: pointer[0])

    widgets.handle.pressed.emit()
    pointer[0] = (330, 260)
    qtbot.waitUntil(lambda: card.window_position(widgets) == (300, 240), timeout=1000)
    pointer[0] = (340, 270)
    widgets.handle.released.emit()

    assert card.window_position(widgets) == (310, 250)  # lands where the button was released
    pointer[0] = (900, 900)
    qtbot.wait(50)
    assert card.window_position(widgets) == (310, 250)  # released: no longer following


@pytest.mark.parametrize(
    ("release", "dragged"), [((100, 100), False), ((103, 97), False), ((105, 100), True)]
)
def test_small_movements_are_still_clicks(release, dragged) -> None:
    assert card.is_drag((100, 100), release) is dragged
