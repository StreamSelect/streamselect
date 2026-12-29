"""Settings' side menu (owner, 2026-12-26): one long page, a menu that jumps around it and
follows it, find narrowing the menu, and both side columns collapsing.

Clicks are real mouse clicks on the drawn rows; what is checked is where things are drawn.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, QPointF, QEvent, Qt
from PyQt6.QtGui import QHelpEvent, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (QAbstractSlider, QApplication, QGroupBox, QLabel, QToolTip, QVBoxLayout,
                             QWidget)

from streamselect.core.config import Config
from streamselect.gui.icon_utils import label_role
from streamselect.gui.settings_dialog import SECTIONS, SettingsDialog
from streamselect.gui.side_list import STRIP_WIDTH
from tests.conftest import destroy_widget


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _settle(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


@pytest.fixture
def make(qapp):
    from tests.conftest import destroy_widget
    made = []

    def _make(config=None):
        dlg = SettingsDialog(config or Config())
        made.append(dlg)
        dlg.resize(dlg.minimumWidth(), 700)
        dlg.show()
        _settle(qapp)
        return dlg
    yield _make
    for dlg in made:
        destroy_widget(dlg)


@pytest.fixture
def dialog(make):
    return make()


def _click(qapp, widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())
    _settle(qapp)


def _section(dialog, sid):
    return ("section", dialog._nav.index_of(sid))


def _group(dialog, sid, title):
    return ("group", dialog._nav.index_of(sid), title)


def _top(dialog, widget) -> int:
    return widget.mapTo(dialog._nav.scroll.viewport(), QPoint(0, 0)).y()


def _box(dialog, sid, title):
    page = dialog._nav.page(dialog._nav.index_of(sid))
    return next(b for b in page.findChildren(QGroupBox) if b.title() == title)


def _lit(dialog):
    return [k for k, r in dialog._nav.menu.rows.items() if r.current]


def _find(qapp, dialog, text):
    dialog._nav.find_box.setText(text)
    dialog._nav.find_box._emit_filter_changed()          # the pause in typing
    _settle(qapp)


def test_the_menu_lists_every_section_in_order_without_headings(dialog):
    menu = dialog._nav.menu
    assert list(menu.rows) == [("section", i) for i in range(dialog._nav.count())]
    declared = [s[1] for s in SECTIONS]
    texts = [r.spec.text for r in menu.rows.values()]
    assert texts == [t for t in declared if t in texts]
    assert len({r.spec.icon for r in menu.rows.values()}) == len(texts), "told apart when collapsed"


def test_the_arrow_shows_a_sections_groups_and_a_click_on_one_goes_there(dialog, qapp):
    menu = dialog._nav.menu
    before = dialog._nav.scroll.verticalScrollBar().value()
    _click(qapp, menu.rows[_section(dialog, "interface")].arrow)
    assert dialog._nav.scroll.verticalScrollBar().value() == before, "the arrow only opens"
    key = _group(dialog, "interface", "Channel List")
    assert menu.rows[key].name.x() > menu.rows[_section(dialog, "interface")].name.x(), "indented"
    _click(qapp, menu.rows[key].name)
    assert abs(_top(dialog, _box(dialog, "interface", "Channel List"))) <= 2
    assert _lit(dialog) == [key]
    panel = dialog._nav.help_panel
    assert panel.cursorForPosition(QPoint(30, 12)).block().text() == "CHANNEL LIST", "explanations follow"


def test_a_section_with_one_group_of_its_own_name_has_no_arrow(qapp):
    from streamselect.gui.three_panel_section_nav import ThreePanelSectionNav
    nav = ThreePanelSectionNav()
    for section_id, groups in (("alone", ("Alone",)), ("two", ("Two", "Timings and limits"))):
        page = QWidget()
        lay = QVBoxLayout(page)
        for title in groups:
            lay.addWidget(QGroupBox(title))
        nav.add_section(section_id, section_id.capitalize(), page, "play")
    nav.refresh_menu()
    arrows = [nav.menu.rows[("section", i)].spec.arrow for i in (0, 1)]
    destroy_widget(nav)
    assert arrows[0] == "" and arrows[1] != ""


def test_the_last_section_lights_up_though_it_cannot_reach_the_top(dialog, qapp):
    key = _section(dialog, "sidebar")
    _click(qapp, dialog._nav.menu.rows[key].name)
    assert _lit(dialog) == [key]
    assert 0 <= _top(dialog, dialog._nav._holders[key[1]]) < dialog._nav.scroll.viewport().height()


def test_scrolling_lights_every_section_in_turn(dialog, qapp):
    bar = dialog._nav.scroll.verticalScrollBar()
    seen = [dialog._nav.current_row()]
    while bar.value() < bar.maximum():
        for _ in range(3):
            bar.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepAdd)
        _settle(qapp, 2)
        dialog._nav._follow.timeout.emit()               # its turn, without waiting for the clock
        if dialog._nav.current_row() != seen[-1]:
            seen.append(dialog._nav.current_row())
    assert seen == list(range(dialog._nav.count()))


def test_scrolling_asks_qt_where_things_are_once_not_every_step(dialog, qapp, monkeypatch):
    """Each question can wait on a busy background thread: a step cost 200 ms (2026-12-26)."""
    nav, asked = dialog._nav, []
    real = nav._y
    monkeypatch.setattr(nav, "_y", lambda w: asked.append(w) or real(w))
    bar = nav.scroll.verticalScrollBar()
    for _ in range(5):
        bar.triggerAction(QAbstractSlider.SliderAction.SliderPageStepAdd)
        nav._follow_page()
    once = len(asked)
    for _ in range(5):
        bar.triggerAction(QAbstractSlider.SliderAction.SliderPageStepAdd)
        nav._follow_page()
    assert 0 < once == len(asked)
    dialog._sports_page.advanced_toggle.click()           # the page grew: what is below moved
    _settle(qapp)
    nav._follow_page()
    assert len(asked) > once


def test_the_highlight_follows_a_real_scroll_by_itself(dialog, qapp):
    dialog._nav.scroll.verticalScrollBar().triggerAction(QAbstractSlider.SliderAction.SliderToMaximum)
    QTest.qWait(150)
    assert dialog._nav.section_id(dialog._nav.current_row()) == SECTIONS[-1][0]


def test_the_wheel_over_a_value_scrolls_the_page_and_keeps_the_value(dialog, qapp):
    combo, bar = dialog._buffer_combo, dialog._nav.scroll.verticalScrollBar()
    dialog._nav.set_current_row(dialog._nav.index_of("playback"))
    _settle(qapp)
    was, at = combo.currentIndex(), bar.value()
    assert 0 < was < combo.count() - 1, "it could change either way"
    centre = combo.rect().center()
    QApplication.sendEvent(combo, QWheelEvent(
        QPointF(centre), QPointF(combo.mapToGlobal(centre)), QPoint(0, 0), QPoint(0, -120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    _settle(qapp)
    assert combo.currentIndex() == was and bar.value() > at


def test_find_leaves_only_matching_groups_and_the_whole_page(dialog, qapp):
    menu = dialog._nav.menu
    _find(qapp, dialog, "refresh")             # opens the Advanced rows that match
    _find(qapp, dialog, "")
    height = dialog._nav.scroll.widget().height()
    _find(qapp, dialog, "refresh")
    groups = [k for k in menu.rows if k[0] == "group"]
    assert _group(dialog, "playback", "Network") in groups and _group(dialog, "metadata", "EPG") in groups
    assert _group(dialog, "playback", "Player") not in groups and _section(dialog, "sidebar") not in menu.rows
    for key, row in menu.rows.items():
        assert row.chip is not None and row.chip.geometry().right() <= row.width()
        if key[0] == "section":
            assert row.spec.count == sum(menu.rows[g].spec.count for g in groups if g[1] == key[1])
    assert _lit(dialog) == [groups[0]], "at the first match"
    tints = [t for ts in dialog._help._tints.values() for t in ts]
    assert len(tints) == sum(menu.rows[g].spec.count for g in groups), "every match is tinted, in every section"
    assert dialog._nav.scroll.widget().height() == height
    _find(qapp, dialog, "zzz")
    assert [r.spec.text for r in menu.rows.values()] == ["No setting matches"]
    _find(qapp, dialog, "")
    assert list(menu.rows) == [("section", i) for i in range(dialog._nav.count())]


def test_collapsed_the_menu_is_icons_that_still_go_there(dialog, qapp):
    nav = dialog._nav
    nav.set_current_row(nav.index_of("sports"))
    _settle(qapp)
    page = nav.scroll.width()
    _click(qapp, nav.menu.collapse_button)
    assert nav.menu.width() == STRIP_WIDTH and nav.scroll.width() > page
    assert nav.section_id(nav.current_row()) == "sports", "collapsing moves nothing"
    _click(qapp, nav.menu.strip_buttons["interface"])
    assert abs(_top(dialog, nav._holders[nav.index_of("interface")])) <= 2
    _click(qapp, nav.menu.find_button)
    assert nav.menu.width() == nav.menu.WIDTH and nav.find_box.hasFocus()


def test_collapsed_explanations_show_on_hover(dialog, qapp):
    nav = dialog._nav
    page = nav.page(nav.index_of("playback"))
    label = next(w for w in page.findChildren(QLabel) if w.text() == "Buffering:")

    def hover():
        QToolTip.hideText()
        QApplication.sendEvent(label, QHelpEvent(QEvent.Type.ToolTip, QPoint(3, 3), label.mapToGlobal(QPoint(3, 3))))
        return QToolTip.text()
    wide = nav.scroll.width()
    _click(qapp, nav.help_collapse)
    assert not nav.help_panel.isVisible() and nav.scroll.width() > wide
    assert hover() == dialog._buffer_combo.toolTip() != ""
    _click(qapp, nav.help_expand)
    assert nav.help_panel.isVisible() and nav.scroll.width() == wide


def test_the_menu_and_explanations_come_back_as_they_were_left(make, qapp):
    config = Config()
    first = make(config)
    _click(qapp, first._nav.menu.rows[_section(first, "playback")].arrow)
    _click(qapp, first._nav.menu.collapse_button)
    _click(qapp, first._nav.help_collapse)
    first.reject()
    again = make(config)
    assert again._nav.menu.collapsed and again._nav.help_collapsed
    _click(qapp, again._nav.menu.open_button)
    assert _group(again, "playback", "Network") in again._nav.menu.rows


def test_up_and_down_walk_the_menu_from_the_find_box(dialog, qapp):
    dialog._nav.find_box.setFocus()
    QTest.keyClick(dialog._nav.find_box, Qt.Key.Key_Down)
    assert dialog._nav.current_row() == 1
    QTest.keyClick(dialog._nav.find_box, Qt.Key.Key_Up)
    assert dialog._nav.current_row() == 0


def test_every_section_heading_carries_its_icon(dialog):
    for i, holder in enumerate(dialog._nav._holders):
        icon = next(s[2] for s in SECTIONS if s[0] == dialog._nav.section_id(i))
        assert icon in [label_role(w) for w in holder.findChildren(QLabel)]
