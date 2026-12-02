"""The bars between panels: a divider line and a tab whose arrow shows where a click goes.

Tester feedback (2026-12-02): the three grip dots read as a drawing glitch, and a
collapsed details panel gave no sign it was there. The arrow points toward the panel
to collapse it and back out once it is collapsed.
"""
from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QWidget

from streamselect.gui import theme
from streamselect.gui.collapsible_splitter import CollapsibleSplitter
from tests.conftest import destroy_widget


@pytest.fixture
def splitter(qapp):
    s = _splitter()
    yield s
    destroy_widget(s)


def _splitter():
    s = CollapsibleSplitter(Qt.Orientation.Horizontal)
    for _ in range(3):
        s.addWidget(QWidget())
    s.setStretchFactor(0, 0)
    s.setStretchFactor(1, 1)
    s.setStretchFactor(2, 0)
    s.resize(700, 300)
    s.setSizes([150, 400, 150])
    s.show()
    QApplication.processEvents()
    return s


def _ink_x_on_middle_row(handle):
    """Mean x of the arrow's pixels on the tab's middle row, and the tab's centre x."""
    img = handle.grab().toImage()
    y = img.height() // 2
    fill = QColor(theme.COLOR_BG_CARD)
    arrow = QColor(theme.COLOR_SPLITTER_GRIP)
    xs = []
    for x in range(2, img.width() - 2):          # inside the tab, clear of its border
        c = img.pixelColor(x, y)
        # Closer to the arrow's colour than to the tab's fill.
        d_arrow = abs(c.red() - arrow.red()) + abs(c.green() - arrow.green()) + abs(c.blue() - arrow.blue())
        d_fill = abs(c.red() - fill.red()) + abs(c.green() - fill.green()) + abs(c.blue() - fill.blue())
        if d_arrow < d_fill:
            xs.append(x)
    # The divider sits on the pixel centre int(width / 2) + 0.5; so does the tab.
    return (sum(xs) / len(xs) if xs else None), int(img.width() / 2)


def test_the_divider_line_runs_the_whole_bar(qapp, splitter):
    s = splitter
    img = s.handle(2).grab().toImage()
    line = QColor(theme.COLOR_BORDER)
    for y in (2, img.height() - 3):
        row = [img.pixelColor(x, y) for x in range(img.width())]
        assert any(abs(c.red() - line.red()) + abs(c.green() - line.green()) + abs(c.blue() - line.blue()) < 40
                   for c in row), f"no divider line at y={y}"


def test_the_arrow_points_at_the_panel_and_flips_once_it_is_collapsed(qapp, splitter):
    s = splitter
    details = s.handle(2)
    ink, centre = _ink_x_on_middle_row(details)
    assert ink is not None and ink > centre, "the details bar's arrow points right, toward details"
    s.collapse_panel(2)
    qapp.processEvents()
    ink, centre = _ink_x_on_middle_row(details)
    assert ink is not None and ink < centre, "collapsed, it points back into the window"
    sidebar_ink, sidebar_centre = _ink_x_on_middle_row(s.handle(1))
    assert sidebar_ink < sidebar_centre, "the sidebar's bar points left, toward the sidebar"


def test_hovering_the_bar_changes_how_it_looks(qapp, splitter):
    s = splitter
    handle = s.handle(2)
    before = handle.grab().toImage()
    handle.enterEvent(None)
    after = handle.grab().toImage()
    assert before != after
    handle.leaveEvent(None)
    assert handle.grab().toImage() == before
