"""The watchlist pass must not land on the play the user opened the app to make.

User report: *"why does check monitored series every 60 minutes cause there to
NEVER be a connection? maybe it should check monitored series every 24 hours, no?
60 minutes seems excessive anyway."*

It was never really "every 60 minutes". Two separate things were wrong:

* ``main_window`` fired a FULL pass at ``QTimer.singleShot(0, ...)`` — at launch,
  which is exactly when someone opens the app and presses play. Both failure logs
  show the collision: pass running 03:14:31 / play pressed 03:15:09, and pass at
  03:58:06-09 / play at 03:58:12. On a one-connection account those are the same slot.
* That call runs even when the interval is ``0``, because the interval only governs
  the RECURRING timer. Turning the setting off did not stop it, which is why it kept
  happening after a user had already disabled it.

A pass is one ``get_series_info`` per monitored series per mirror. With 11 series x 3
mirrors at ~1-11s a call that is a ~3 minute pass. New episodes appear at most daily,
so hourly bought nothing and spent the connection twelve times more often than needed.
"""
from __future__ import annotations

def test_the_startup_delay_is_long_enough_to_clear_the_launch_burst():
    from streamselect.gui.main_window import _WATCHLIST_STARTUP_DELAY_MS

    assert _WATCHLIST_STARTUP_DELAY_MS >= 60_000, (
        "a delay under a minute still overlaps source tests, filter restore and "
        "the migration pass — the busiest part of launch")
