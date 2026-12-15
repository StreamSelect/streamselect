"""Discover builds its collapsed shelves a few per event-loop turn.

All at once froze the window 0.8 s when Discover opened (owner's log,
2026-12-15). The page's finishing steps wait for the last strip.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from streamselect.gui import discover_view as dv


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(qapp, owned_widgets, tmp_path):
    from streamselect.core.config import Config
    from streamselect.gui.discover_workers import _ShelfData

    ic = MagicMock()
    v = owned_widgets.own(dv.DiscoverView(MagicMock(), Config(config_dir=tmp_path), ic))
    keys = [f"decade:{1900 + 10 * i}" for i in range(dv._STRIPS_PER_TURN * 2 + 1)]
    for key in keys:              # the arrival path: buffered, debounce timer armed
        v._on_shelf_ready(_ShelfData(title=key, shelf_key=key, cards=[], header_only=True))
    v._batch_timer.stop()
    assert len(v._pending_collapsed) == len(keys)
    return v, keys


def test_the_timer_builds_one_slice_per_turn(view, qtbot):
    v, keys = view

    v._flush_pending_collapsed(dv._STRIPS_PER_TURN)

    assert len([k for k in keys if k in v._shelf_widgets]) == dv._STRIPS_PER_TURN
    qtbot.waitUntil(lambda: all(k in v._shelf_widgets for k in keys), timeout=3000)
    assert v._pending_collapsed == []


def test_load_finished_waits_for_the_last_strip(view, qtbot, monkeypatch):
    v, keys = view
    built_when_finished = []
    monkeypatch.setattr(v, "_previews_soon",
                        lambda: built_when_finished.append(sum(k in v._shelf_widgets for k in keys)))

    v._on_load_finished()

    assert built_when_finished == []               # still building
    qtbot.waitUntil(lambda: bool(built_when_finished), timeout=3000)
    assert built_when_finished == [len(keys)]


def test_a_full_flush_still_builds_everything_at_once(view):
    v, keys = view
    v._flush_pending_collapsed()
    assert all(k in v._shelf_widgets for k in keys)
