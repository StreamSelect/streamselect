"""Launch freezes and the logging that explains the next one.

Owner, 2026-12-14: "fix the issues with the startup of short freezes and also
add appropriate information to be logged so that additional issues can be
solved". The freeze log showed the Sources editor (0.85-1.4 s) built at launch
for a screen most launches never open, and the Watch Alerts guide load running
in a worker while the window was built.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from loguru import logger


class _Section:
    """Just enough of a sidebar section for the load helper."""

    def __init__(self):
        self._executor = MagicMock()

    def _bg_refresh(self):
        pass


@pytest.fixture
def launch_hold():
    from streamselect.gui.sidebar import background_refresh as bg
    bg.hold_loads_for_launch()
    yield bg
    bg._launch_waiting = None


def test_sidebar_loads_wait_for_the_window_then_start_once(launch_hold):
    sec = _Section()
    launch_hold.submit_load(sec)
    launch_hold.submit_load(sec)          # a second refresh during the build
    sec._executor.submit.assert_not_called()

    launch_hold.release_launch_loads()
    sec._executor.submit.assert_called_once_with(sec._bg_refresh)

    launch_hold.submit_load(sec)          # after launch: straight away
    assert sec._executor.submit.call_count == 2


def test_outside_a_launch_a_load_starts_at_once():
    from streamselect.gui.sidebar import background_refresh as bg
    assert bg._launch_waiting is None
    sec = _Section()
    bg.submit_load(sec)
    sec._executor.submit.assert_called_once()


def test_a_slow_query_is_logged_with_its_thread_and_caller(tmp_path, monkeypatch):
    from sqlalchemy import text

    from streamselect.core.database import Database

    monkeypatch.setenv("STREAMSELECT_SLOW_QUERY_MS", "0")
    db = Database(f"sqlite:///{tmp_path / 'slow.db'}")
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level="INFO")
    try:
        with db.session_scope(commit=False) as session:
            session.execute(text("select 1"))
    finally:
        logger.remove(sink)
    slow = [line for line in lines if "slow query" in line]
    assert slow, lines
    assert "MainThread" in slow[0] and "test_launch_freeze_fixes.py" in slow[0], slow[0]
    assert "select 1" in slow[0]


def test_a_fast_query_is_not_logged(tmp_path, monkeypatch):
    from sqlalchemy import text

    from streamselect.core.database import Database

    monkeypatch.delenv("STREAMSELECT_SLOW_QUERY_MS", raising=False)
    db = Database(f"sqlite:///{tmp_path / 'fast.db'}")
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level="INFO")
    try:
        with db.session_scope(commit=False) as session:
            session.execute(text("select 1"))
    finally:
        logger.remove(sink)
    assert not [line for line in lines if "slow query" in line]


def test_every_timed_step_still_exists_and_is_wrapped():
    from streamselect.gui import ui_phase_marks as marks

    marks.install()
    import importlib
    for module, cls_name, method, _name in marks.MARKS:
        fn = getattr(importlib.import_module(module), cls_name).__dict__[method]
        assert hasattr(fn, "__wrapped__"), f"{cls_name}.{method} is not timed"


def test_a_slow_step_reaches_the_log_at_info(monkeypatch):
    from streamselect.gui import ui_phase

    monkeypatch.setattr(ui_phase, "SLOW_PHASE_MS", 0)
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level="INFO")
    try:
        with ui_phase.phase("test.step"):
            pass
    finally:
        logger.remove(sink)
    assert any("phase test.step took" in line for line in lines), lines


def test_the_sources_editor_is_built_only_when_sources_needs_it(qapp, qtbot, tmp_path):
    from streamselect.core.database import Database
    from streamselect.gui.sources_manager_view import SourcesManagerView
    from tests.library_builder import seed

    db = Database(f"sqlite:///{tmp_path / 'src.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source("p1")

    built = []

    def factory():
        from streamselect.gui.provider_editor import ProviderEditorView
        built.append(ProviderEditorView(db))
        return built[-1]

    view = SourcesManagerView(SimpleNamespace(), db, None, editor_factory=factory)
    qtbot.addWidget(view)
    view.refresh()
    view.set_provider_busy("p1", True)
    view.on_deactivate()
    assert built == [], "nothing on the Sources screen was shown yet"

    view.select_provider("p1")
    assert len(built) == 1 and built[0]._provider_id == "p1"
    view.select_provider("p1")
    assert len(built) == 1, "built once"
    view.deleteLater()
