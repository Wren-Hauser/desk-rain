"""Run blocking work (network, disk) off the UI thread and hand the outcome back to it."""

import logging
from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QObject, QThreadPool, QTimer

from desk_rain.core.errors import DeskRainError

logger = logging.getLogger(__name__)


def run_in_background[T](
    pool: QThreadPool,
    ui_context: QObject,
    task: Callable[[], T],
    on_success: Callable[[T], None],
    on_error: Callable[[str], None],
) -> None:
    """Run ``task`` on ``pool``; then call ``on_success(result)`` or ``on_error(message)`` on
    ``ui_context``'s thread (the UI thread). Widgets must only be touched from that thread.

    If ``ui_context`` has been destroyed by then (window closed), Qt drops the callback.
    """

    def work() -> None:
        # Bind values with partial: `exc` is unbound once its except block ends, and the
        # callback runs later, on another thread.
        try:
            deliver = partial(on_success, task())
        except DeskRainError as exc:
            deliver = partial(on_error, str(exc))
        except Exception as exc:  # a bug, not an expected failure: log it, keep the UI alive
            logger.exception("background task failed")
            deliver = partial(on_error, f"Something went wrong: {exc}")
        # A context object makes Qt queue the call onto that object's thread.
        QTimer.singleShot(0, ui_context, deliver)

    pool.start(work)
