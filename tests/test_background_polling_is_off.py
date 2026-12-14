"""Speculative background work against the source is OFF unless asked for.

A user, after a day of diagnosing it, measured the series-monitor pass against a
full source refresh: 234 requests versus 1. The recurring series poll and its
interval setting were therefore removed; the monitor now runs only after a
catalog refresh (``check_provider``).

Pinned here:

* the series monitor has no recurring timer and no startup ``check_all`` pass,
* the signal check is off by default.
"""

from __future__ import annotations

from streamselect.core.config import Config


def test_the_signal_check_is_off_by_default():
    assert Config().signal_check_enabled is False


def test_main_window_has_no_series_monitor_startup_check_all():
    """The monitor runs only after a catalog refresh, never at launch."""
    from pathlib import Path as _P

    import streamselect.gui.main_window as mw

    text = _P(mw.__file__).read_text(encoding="utf-8")
    assert "series_monitor.check_all" not in text
    assert "series_monitor.start_scheduler" not in text


def test_series_monitor_has_no_recurring_scheduler():
    from streamselect.core.series_monitor import SeriesMonitorManager

    assert not hasattr(SeriesMonitorManager, "start_scheduler")
    assert not hasattr(SeriesMonitorManager, "check_all")
