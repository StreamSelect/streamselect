"""The Watch Alerts movie list checks availability off the UI thread.

On the UI thread the check froze the window for 0.4 s just after launch
(owner's log, 2026-12-15). Only the newest request's answer is drawn.
"""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest

from streamselect.core.config import Config


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def section(qapp, qtbot, tmp_path, monkeypatch):
    from streamselect.gui.sidebar.alerts import WatchAlertsSection

    threads, gate = [], threading.Event()

    def compute(self):
        threads.append(threading.current_thread())
        gate.wait(5)
        return None, {}

    monkeypatch.setattr(WatchAlertsSection, "_compute_alert_availability", compute)
    sec = WatchAlertsSection(Config(config_dir=tmp_path), MagicMock())
    qtbot.addWidget(sec)
    drawn = []
    real = sec._render_vod_rules
    sec._render_vod_rules = lambda *a: (drawn.append(a), real(*a))
    yield sec, threads, gate, drawn
    gate.set()
    sec.shutdown()
    sec.deleteLater()


def test_the_check_runs_off_the_ui_thread_and_then_draws(section, qtbot):
    sec, threads, gate, drawn = section
    gate.set()                               # let the constructor's own refresh finish
    qtbot.wait(100)
    threads.clear(), drawn.clear(), gate.clear()

    sec.refresh_vod_rules()
    assert drawn == []                       # returned before the answer came
    gate.set()
    qtbot.waitUntil(lambda: len(drawn) == 1, timeout=3000)

    assert threads and all(t is not threading.main_thread() for t in threads)


def test_only_the_newest_request_is_drawn(section, qtbot):
    sec, threads, gate, drawn = section
    gate.set()
    qtbot.wait(100)
    drawn.clear()
    gate.clear()

    sec.refresh_vod_rules()
    sec.refresh_vod_rules()
    gate.set()
    qtbot.waitUntil(lambda: len(drawn) >= 1, timeout=3000)
    qtbot.wait(100)

    assert len(drawn) == 1


def test_no_database_draws_at_once(qapp, qtbot, tmp_path):
    from streamselect.gui.sidebar.alerts import WatchAlertsSection

    sec = WatchAlertsSection(Config(config_dir=tmp_path), None)
    qtbot.addWidget(sec)
    drawn = []
    sec._render_vod_rules = lambda *a: drawn.append(a)
    sec.refresh_vod_rules()
    assert drawn == [(None, {})]
    sec.shutdown()
    sec.deleteLater()
