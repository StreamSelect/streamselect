"""Launch smoke test — the full ``MainWindow`` constructs without crashing.

Regression guard for a class of bug the rest of the suite could not catch: an
init-ordering crash in ``setup_ui()`` where ``create_content_area()`` wired the
embedded Full-History view's trail-map to ``self._poster_lightbox`` *before*
that attribute was created, so the real app raised ``AttributeError`` on launch
while ``pytest tests/ -q`` stayed green (nothing else boots the window).

Run in a SUBPROCESS: constructing the real ``MainWindow`` spins up ~20 managers
plus background threads, and doing that in-process inside the shared pytest
``QApplication`` both crashes at teardown and destabilises later tests. A child
process isolates all of it — a launch crash (or a segfault) then shows up
cleanly as a non-zero exit this test asserts against. ``HOME`` is pointed at a
tmp dir so the child never touches the real user config (the ``_isolate_user_config``
guarantee, enforced across the process boundary).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PyQt6")

_REPO_ROOT = Path(__file__).resolve().parents[1]

# Constructs the full window with only the mpv player + async pool stubbed, then
# asserts setup_ui() completed (both trail-maps wired — the exact crash point).
_CHILD = r"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from pathlib import Path
from unittest.mock import MagicMock

for sub in (".config/streamselect", ".local/share/streamselect", ".cache/streamselect/images"):
    (Path.home() / sub).mkdir(parents=True, exist_ok=True)

from PyQt6.QtWidgets import QApplication
import streamselect.gui.main_window as mw

mw.PlayerManager = lambda *a, **k: MagicMock()        # no real mpv process
mw.MainWindow._submit_job = lambda self, *a, **k: None  # no background pool

from streamselect.core.config import Config

app = QApplication([])
config, _ = Config.load()
win = mw.MainWindow(config)

# setup_ui() ran to completion — the crash was create_content_area() ->
# _connect_trail_map_signals(<explore view>.trail_map) ->
# self._poster_lightbox.show_pixmap, before _poster_lightbox existed.
assert win._poster_lightbox is not None
# PERF-16: the Similar-titles lightbox and the Explore trail-map are no longer
# built in setup_ui — they build on first open (main_window_overlays.py).
assert "_lightbox" not in win.__dict__, "Similar lightbox must not build at launch"
assert "_trail_map" not in win.__dict__, "Explore trail-map must not build at launch"
# Explore views are built lazily, so the same init-order hazard now lives in
# _ensure_explore_view — build one for real to keep it covered.
assert win.explore_views == {}, "Explore views start unbuilt (lazy)"
for _key in ("history", "favorites", "queue", "recommended"):
    _view = win._ensure_explore_view(_key)
    assert _view.trail_map is not None
    assert win._ensure_explore_view(_key) is _view, "cached, not rebuilt"

# Build the two overlays for real, post-launch — this is the same
# _poster_lightbox init-order hazard this file exists to catch, now guarded at
# first-open time instead of at setup_ui time.
_lightbox = win._ensure_similar_lightbox()
assert _lightbox is not None
assert win._ensure_similar_lightbox() is _lightbox, "cached, not rebuilt"
_trail_map = win._ensure_trail_map()
assert _trail_map is not None
assert win._ensure_trail_map() is _trail_map, "cached, not rebuilt"

# Launch work that slowed the first channel list waits for it (2026-12-15):
# the filter counts and the maintenance tasks. No list ever comes here
# (_submit_job is stubbed), so both are still waiting.
_waiting = [getattr(cb, "__name__", "") for cb, _ms in (win._first_list_waiters or ())]
assert "initialize_filter_stats" in _waiting, _waiting
assert "run_pending" in _waiting, _waiting
# The Sources editor is built when Sources first needs it, not at launch;
# build it for real so its wiring (_build_provider_editor) is exercised.
assert "provider_editor" not in win.__dict__, "Sources editor must not build at launch"
win.sources_manager_view.start_new_source()
assert win.__dict__.get("provider_editor") is not None

# A result opened from the list puts what is in the search box in its history.
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QStandardItem, QStandardItemModel
_rows = QStandardItemModel()
_rows.appendRow(QStandardItem("a heading: it has no channel id"))
_rows.appendRow(QStandardItem("a result"))
_rows.item(1).setData("a-channel-id", Qt.ItemDataRole.UserRole)
win._set_search_text_silently("hook")
win.channels_list.clicked.emit(_rows.index(0, 0))
assert win.config.search_history == {}, win.config.search_history
win.channels_list.clicked.emit(_rows.index(1, 0))
assert [e["words"] for e in win.config.search_history["search"]] == ["hook"]

# Reopening each main view the way launch does ("Open on startup: Last view used").
from streamselect.gui import start_view
win.__dict__.pop("_first_source_pending", None)
for _name, _mode in (("discover", "discover"), ("epg", "epg"), ("sports", "sports"), ("recipe", "recipe")):
    win.config.start_view, win.config.last_view = "auto", _name
    start_view.apply(win)
    assert win.view_mode == _mode, (_name, win.view_mode)
    win.config.last_view = ""
    start_view.remember(win)
    assert win.config.last_view == _name

# CLOSE IT. The window was built and walked away from, so closeEvent — every
# registered cleanup, the view deactivation sweep, db.close() — ran in no test
# that boots a real window. An exception or an init-order fault anywhere in
# that path is caught here the way this file catches them on the way up: the
# child dies and never prints its marker.
#
# HONEST LIMIT: this does NOT reproduce the a user's SIGSEGV on quit.
# That needs a view loader still RUNNING when its widget is destroyed, and this
# child stubs _run_data, so no loader ever starts. Reverting an earlier change's fix leaves
# this test green — checked, not assumed. The race itself is covered by
# tests/test_shutdown_stops_every_worker.py, which drives real QThreads.
#
# It is still worth closing here: "closeEvent runs to completion on a real,
# fully-built window" is a claim no other test makes.
win.close()
app.processEvents()

print("SMOKE_OK")
sys.stdout.flush()

# Exit through the same path the app takes (GUARD-7, gui/app_exit.py): the
# window is released before the interpreter finalizes, so PyQt's exit-time
# cleanup has no live window to delete mid-walk. This used to end with
# os._exit(0), because that cleanup segfaulted (rc -11, AFTER the marker) on
# some runs; with the release it exits cleanly, and a crash here is now a real
# regression of the exit path, not noise.
from streamselect.gui.app_exit import release_before_exit
release_before_exit(win)
"""


def test_mainwindow_launches(tmp_path):
    env = {
        "HOME": str(tmp_path),  # isolate config/data from the real user dirs
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(_REPO_ROOT),  # import THIS checkout's streamselect, not a stale install
        "QT_QPA_PLATFORM": "offscreen",
    }
    result = subprocess.run(
        [sys.executable, "-c", _CHILD],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0 and "SMOKE_OK" in result.stdout, (
        f"MainWindow failed to launch (rc={result.returncode}).\n"
        f"--- stdout ---\n{result.stdout[-2000:]}\n"
        f"--- stderr ---\n{result.stderr[-3000:]}"
    )
