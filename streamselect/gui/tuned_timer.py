"""A repeating timer whose interval is one of the user's settings (``core/app_tuning.py``).

It reads its setting when made and again when Settings saves
(:func:`apply_settings`), so a new interval counts at once, not at the next start.
"""

from __future__ import annotations

from weakref import WeakSet

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer

from streamselect.core import app_tuning

_timers: "WeakSet[TunedTimer]" = WeakSet()


class TunedTimer(QTimer):
    """Fires every ``app_tuning`` *key*; the caller connects ``timeout`` and starts it."""

    def __init__(self, key: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.setInterval(app_tuning.ms(key))
        _timers.add(self)


def apply_settings() -> None:
    """Give every live timer the interval now in force. An unchanged one keeps its
    place: setting an interval restarts the count."""
    for timer in list(_timers):
        if not sip.isdeleted(timer) and timer.interval() != app_tuning.ms(timer.key):
            timer.setInterval(app_tuning.ms(timer.key))
