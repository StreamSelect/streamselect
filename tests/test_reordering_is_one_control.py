"""Every list you put in your own order moves the same way: by its handle, or with Ctrl+Up
and Ctrl+Down (owner, 2026-12-27: "order menus should be standardized")."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from streamselect.core.config import Config
from streamselect.gui.reorder_list import ReorderList
from streamselect.gui.side_list import ALL_TICKED, NONE, PickerRow

GUI = Path(__file__).resolve().parent.parent / "streamselect" / "gui"
CTRL = Qt.KeyboardModifier.ControlModifier


def _names(lst) -> list[str]:
    return [spec.text for spec in lst.specs()]


@pytest.fixture
def shown(qtbot):
    lst = ReorderList("Letters")
    qtbot.addWidget(lst)
    lst.set_rows(PickerRow(key=("letter", c), text=c, drag=True, tick=ALL_TICKED,
                           actions=(("close", f"Remove {c}"),)) for c in "ABC")
    lst.resize(300, 120)
    lst.show()
    qtbot.waitExposed(lst)
    return lst


def test_a_row_dragged_by_its_handle_lands_where_the_line_is(shown, qtbot):
    a, c = shown.rows[("letter", "A")], shown.rows[("letter", "C")]
    grip = a.handle.geometry().center()
    QTest.mousePress(a, Qt.MouseButton.LeftButton, pos=grip)
    below = c.mapToGlobal(QPoint(0, c.height() - 1)).y()
    a.dragged.emit(a.spec.key, below)                 # offscreen moves carry no button
    line = shown.mover.line
    assert line.isVisible() and line.y() >= c.geometry().bottom() - 1 and line.width() == shown.width()
    with qtbot.waitSignal(shown.changed):
        a.dropped.emit(a.spec.key, below)
    assert _names(shown) == ["B", "C", "A"] and not line.isVisible()


def test_ctrl_and_an_arrow_moves_the_row_and_keeps_it_in_hand(shown):
    shown.rows[("letter", "C")].setFocus()
    QTest.keyClick(shown.rows[("letter", "C")], Qt.Key.Key_Up, CTRL)
    assert _names(shown) == ["A", "C", "B"]
    QTest.keyClick(shown.rows[("letter", "C")], Qt.Key.Key_Up, CTRL)
    QTest.keyClick(shown.rows[("letter", "C")], Qt.Key.Key_Up, CTRL)      # already first
    assert _names(shown) == ["C", "A", "B"]
    QTest.keyClick(shown.rows[("letter", "C")], Qt.Key.Key_Up)            # no Ctrl: not a move
    assert _names(shown) == ["C", "A", "B"]


def test_the_name_ticks_the_row_and_a_button_says_which(shown, qtbot):
    row = shown.rows[("letter", "B")]
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.name.geometry().center())
    assert [s.tick for s in shown.specs()] == [ALL_TICKED, NONE, ALL_TICKED]
    row.box.click()
    assert [s.tick for s in shown.specs()] == [ALL_TICKED] * 3
    with qtbot.waitSignal(shown.actionClicked) as got:
        row.buttons["close"].click()
    assert got.args == [("letter", "B"), "close"]
    assert row.buttons["close"].x() > row.name.geometry().right()


def test_no_list_is_moved_by_buttons_any_more():
    """Move Up / Move Down buttons and Qt's own list dragging are the ways this replaced."""
    found = [p.name for p in GUI.rglob("*.py")
             if any(w in p.read_text() for w in ('"Move Up"', '"↑ Up"', "_btn, \"move_up\"", "InternalMove"))]
    assert not found


def test_preferred_prefixes_are_moved_and_removed_and_saved(qtbot, tmp_path):
    from PyQt6.QtWidgets import QVBoxLayout, QWidget
    from streamselect.gui.preferences_view import PreferencesView
    config = Config(config_dir=tmp_path)
    config.preferred_version_prefixes = ["EN", "US"]
    host = PreferencesView.__new__(PreferencesView)
    QWidget.__init__(host)
    qtbot.addWidget(host)
    host.config = config
    host._setup_version_prefs_section(QVBoxLayout(host))
    host._ver_prefix_input.setText("uk")
    host._add_version_prefix()
    assert config.preferred_version_prefixes == ["EN", "US", "UK"]
    QTest.keyClick(host._ver_prefix_list.rows[("prefix", "UK")], Qt.Key.Key_Up, CTRL)
    assert config.preferred_version_prefixes == ["EN", "UK", "US"]
    host._ver_prefix_list.rows[("prefix", "EN")].buttons["close"].click()
    assert config.preferred_version_prefixes == ["UK", "US"]


def test_a_shelf_can_be_hidden_from_any_zone_and_moves_only_in_its_family(qapp, tmp_path, owned_widgets):
    from tests.conftest import make_discover_manage_dialog
    config = Config(config_dir=tmp_path)
    config.discover_pinned_shelves = ["genre:Action", "platform:Hulu", "genre:Drama", "platform:Max"]
    dlg = owned_widgets.own(make_discover_manage_dialog(config))
    QTest.keyClick(dlg._row_widgets["platform:Max"], Qt.Key.Key_Up, CTRL)
    assert config.discover_pinned_shelves == ["genre:Action", "platform:Max", "genre:Drama", "platform:Hulu"]
    dlg._row_widgets["genre:Action"].buttons["hide"].click()
    assert config.discover_hidden_shelves == ["genre:Action"] and "genre:Action" not in config.discover_pinned_shelves
    assert dlg._row_widgets["genre:Action"].handle is None, "a hidden shelf has no order"
    dlg._row_widgets["genre:Action"].buttons["undo"].click()
    assert "genre:Action" in dlg._collapsed and not config.discover_hidden_shelves and dlg._changed
