"""Run a callable on the main thread, from any thread.

``QTimer.singleShot(0, fn)`` called from a plain Python thread never fires: the
timer belongs to the calling thread, which runs no Qt event loop. The recorder's
countdown and "waiting to record" notices went that way and were never shown
(found 2026-12-03). A signal on an object that lives on the main thread is queued
there whichever thread emits it.
"""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal


class MainThreadCall(QObject):
    """Create on the main thread; call ``hop(fn)`` from anywhere to run *fn* there."""

    _queued = pyqtSignal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._queued.connect(self._run)

    def hop(self, fn: Callable[[], None]) -> None:
        self._queued.emit(fn)

    @staticmethod
    def _run(fn: Callable[[], None]) -> None:
        fn()
