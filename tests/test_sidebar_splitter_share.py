"""Opening and closing a sidebar section is a round trip.

Owner, 2026-12-13: clicking the Recordings header over and over made Watch Alerts
taller on every click. Closing shared the freed height by SIZE; opening took it
back only from sections above their preferred height, which Watch Alerts never
is, so it kept what it was given. The sizes here are the owner's saved sidebar.
"""

from __future__ import annotations

import pytest

from streamselect.gui.sidebar import splitter_share as share


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def _pref(rows: int) -> int:
    return 26 + rows * 37 + 8


SIZES = [329, 145, 145, 177, 182]          # Watch Alerts, Recordings, Recommended, Queue, History
OPEN_FLOORS = [_pref(9), _pref(3), _pref(3), _pref(5), _pref(4)]
HARD = [36] * 5
CAPS = [10_000] * 5
REC = 1


def _cycle(sizes, loans, *, keep_ledger=True):
    """Close then open Recordings, settling the ledger the way the section does."""
    sizes, given = share.release(sizes, REC, CAPS, loans if keep_ledger else {})
    for i, px in given.items():
        loans[i] = loans.get(i, 0) + px
    floors = list(OPEN_FLOORS)
    floors[REC] = share.COLLAPSED_H
    sizes, taken = share.grow(sizes, REC, 145, floors, HARD, loans if keep_ledger else {})
    for i, px in taken.items():
        loans[i] = loans.get(i, 0) - px
    return sizes


def test_five_open_close_cycles_leave_every_section_where_it_was():
    sizes, loans = list(SIZES), {}
    for _ in range(5):
        sizes = _cycle(sizes, loans)
        assert sizes == SIZES, f"one cycle moved the sidebar from {SIZES} to {sizes}"
    assert not any(loans.values()), loans


def test_without_the_ledger_watch_alerts_grows():
    """The bug, kept as evidence: proportional sharing alone is not a round trip."""
    sizes, loans = list(SIZES), {}
    for _ in range(3):
        sizes = _cycle(sizes, loans, keep_ledger=False)
    assert sizes[0] > SIZES[0] and sizes[REC] < SIZES[REC], sizes


def test_closing_never_pushes_a_neighbour_past_its_maximum():
    caps = [10_000, 10_000, 150, 10_000, 10_000]
    new, given = share.release([300, 200, 140, 200, 200], REC, caps, {})
    assert new[2] <= 150
    assert sum(new) == 1040 and sum(given.values()) == 200 - share.COLLAPSED_H


def test_real_section_close_records_loans_and_reopen_restores_sizes(qapp, tmp_path):
    from unittest.mock import MagicMock

    from PyQt6.QtWidgets import QSplitter, QTextEdit
    from PyQt6.QtCore import Qt

    from streamselect.core.config import Config
    from streamselect.gui.sidebar.recordings import RecordingsSection

    sec = RecordingsSection(Config(config_dir=tmp_path), MagicMock())
    above, below = QTextEdit(), QTextEdit()
    splitter = QSplitter(Qt.Orientation.Vertical)
    for w in (above, sec, below):
        splitter.addWidget(w)
    splitter.resize(300, 900)
    splitter.show()
    for n in range(12):
        sec.recordings_list.addItem(f"row {n}")
    if sec.is_collapsed:
        sec.set_collapsed(False)
    qapp.processEvents()
    target = max(sec.preferred_expanded_height(), sec._expanded_height)
    open_h = target + 20
    splitter.resize(300, 600 + open_h + 2 * splitter.handleWidth())
    qapp.processEvents()
    splitter.setSizes([300, open_h, 300])
    sec._expanded_height = open_h
    qapp.processEvents()
    before = splitter.sizes()

    sec.set_collapsed(True)
    qapp.processEvents()
    after_close = splitter.sizes()
    freed = open_h - after_close[1]
    assert freed > 0
    assert sec._splitter_loans
    assert sum(sec._splitter_loans.values()) == freed

    sec.set_collapsed(False)
    qapp.processEvents()
    assert not sec._splitter_loans
    for a, b in zip(splitter.sizes(), before):
        assert abs(a - b) <= 2, (splitter.sizes(), before)
    from tests.conftest import destroy_widget
    destroy_widget(splitter)


def test_a_section_reopens_at_the_height_it_was_closed_at(qapp, tmp_path):
    """Owner, 2026-12-13: Watch Alerts dragged down to 152px jumped back to its
    preferred height (up to 367px) after a close and reopen."""
    from unittest.mock import MagicMock

    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QSplitter, QTextEdit

    from streamselect.core.config import Config
    from streamselect.gui.sidebar.recordings import RecordingsSection

    sec = RecordingsSection(Config(config_dir=tmp_path), MagicMock())
    for i in range(12):
        sec.recordings_list.addItem(f"row {i}")
    small = sec.preferred_expanded_height() - 40
    assert small > sec.min_expanded_height()
    splitter = QSplitter(Qt.Orientation.Vertical)
    splitter.addWidget(sec)
    splitter.addWidget(QTextEdit())
    splitter.resize(300, 900)
    splitter.show()
    if sec.is_collapsed:
        sec.set_collapsed(False)
    sec.note_user_height(small)
    splitter.setSizes([small, 900 - small - splitter.handleWidth()])
    qapp.processEvents()
    before = splitter.sizes()[0]

    sec.set_collapsed(True)
    qapp.processEvents()
    sec.set_collapsed(False)
    qapp.processEvents()

    after = splitter.sizes()[0]
    assert abs(after - before) <= 2, f"closed at {before}px, reopened at {after}px"
    from tests.conftest import destroy_widget
    destroy_widget(splitter)
