"""A pinned channel must do something, with or without guide data.

User report (2026): "It just shows 'My Channels' but right click nor left click does
anything", and a channel with no guide data had no way to be played. Playing a channel
and knowing what is on it are unrelated; these drive the real timeline."""

from __future__ import annotations

from datetime import timedelta

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest

from streamselect.core.guide_shows import GuideChannel
from streamselect.gui.guide_timeline import GuideTimeline, TimelineGroup, TimelineRow


@pytest.fixture
def line(qtbot):
    """One pinned channel the guide knows nothing about."""
    view = GuideTimeline(timedelta(minutes=30), timedelta(hours=5))
    qtbot.addWidget(view)
    view.resize(900, 10)
    view.set_groups([TimelineGroup("Pinned", (TimelineRow(GuideChannel(id="ch1", title="KISS TV"), pinned=True),))])
    view.show()
    return view, QPoint(60, view.placed[0][0] + 12)


def test_a_click_selects_and_a_double_click_plays(line, qtbot):
    view, name = line
    with qtbot.waitSignal(view.picked) as picked:
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=name)
    with qtbot.waitSignal(view.played) as played:
        QTest.mouseDClick(view, Qt.MouseButton.LeftButton, pos=name)
    assert picked.args == played.args == ["ch1"]


def test_a_right_click_asks_for_the_channel_menu(line, qtbot):
    view, name = line
    with qtbot.waitSignal(view.menuRequested) as asked:
        view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, name, view.mapToGlobal(name)))
    row, block, _pos = asked.args
    assert row.channel.id == "ch1" and block is None


def test_its_buttons_unpin_and_remove_and_say_so(line, qtbot):
    view, _name = line
    pin, remove = view.button_rects(view.placed[0][0])
    assert "Unpin" in view.tip(pin.center()) and "Remove" in view.tip(remove.center())
    with qtbot.waitSignal(view.pinToggled) as unpinned:
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=pin.center())
    assert unpinned.args == ["ch1", False]


def test_the_keyboard_reaches_it(line, qtbot):
    view, _name = line
    with qtbot.waitSignal(view.picked):
        QTest.keyClick(view, Qt.Key.Key_Down)
    with qtbot.waitSignal(view.played) as played:
        QTest.keyClick(view, Qt.Key.Key_Return)
    assert played.args == ["ch1"]
