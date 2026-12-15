"""A filter section keeps its rows when only the counts change.

Each time the filter counts came in, every section deleted and rebuilt all its
row widgets, freezing the window for 0.35-0.73 s (owner's log, 2026-12-15). The
usual refresh moves only the numbers, so the rows stay and their counts change.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from streamselect.gui.filter_group_row import _Section


def _section(qtbot):
    sec = _Section("language", "Language", config=MagicMock(), initially_expanded=True)
    qtbot.addWidget(sec)
    sec.resize(300, 400)
    sec.show()
    return sec


def _shown_counts(sec) -> list[str]:
    return [r._count_lbl.text() for r in sec._rows]


def test_same_values_keep_the_rows_and_show_the_new_counts(qtbot):
    sec = _section(qtbot)
    sec.set_flat_items([("en", "English", 1200), ("fr", "French", 40)])
    rows = list(sec._rows)
    sec.restore_selection({"en"})

    sec.set_flat_items([("en", "English", 1350), ("fr", "French", 41)])

    assert sec._rows == rows and all(r is s for r, s in zip(sec._rows, rows))
    assert _shown_counts(sec) == ["1,350", "41"]
    assert not rows[0]._count_lbl.isHidden() and rows[0]._count_lbl.text() == "1,350"
    assert [r.is_checked() for r in sec._rows] == [True, False]   # selection kept


def test_changed_values_rebuild_the_rows(qtbot):
    sec = _section(qtbot)
    sec.set_flat_items([("en", "English", 1200), ("fr", "French", 40)])
    old = list(sec._rows)

    sec.set_flat_items([("en", "English", 1200), ("de", "German", 7)])

    assert all(r is not o for r, o in zip(sec._rows, old))
    assert [r.key() for r in sec._rows] == ["en", "de"]
    assert _shown_counts(sec) == ["1,200", "7"]


def test_a_count_that_reaches_zero_rebuilds_the_row_without_a_number(qtbot):
    sec = _section(qtbot)
    sec.set_flat_items([("en", "English", 5)])
    old = sec._rows[0]

    sec.set_flat_items([("en", "English", 0)])

    assert sec._rows[0] is not old and sec._rows[0]._count_lbl is None


def test_grouped_rows_are_kept_and_their_counts_change(qtbot):
    sec = _section(qtbot)
    groups = [("Europe", 50, [("fr", "France", 30), ("de", "Germany", 20)])]
    sec.set_grouped_items(groups)
    group = sec._groups[0]

    sec.set_grouped_items([("Europe", 55, [("fr", "France", 33), ("de", "Germany", 22)])])

    assert sec._groups == [group]
    assert group._count_lbl.text() == "55"
    assert [r._count_lbl.text() for r in group._children] == ["33", "22"]
