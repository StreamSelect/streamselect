"""The TV guide's tour: every tab ringed in turn, then the controls of the tab on screen."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtWidgets import QMainWindow

from streamselect.gui import tour_registry
from streamselect.gui.epg_view import TABS, WHATS_ON
from streamselect.gui.guide_tour import GUIDE_TOUR_KEY, _stops
from tests.test_always_on import library, view  # noqa: F401 (fixtures)


@pytest.fixture
def host(view, qtbot):  # noqa: F811
    host = QMainWindow()
    qtbot.addWidget(host)
    host.config = view.config
    host.epg_view = view
    host.setCentralWidget(view)
    host.resize(1200, 760)
    host.show()
    view.show()
    yield host
    view.setParent(None)              # the guide's own fixture ends it


def test_it_starts_when_the_guide_has_loaded_and_rings_each_tab(host, view, qtbot):  # noqa: F811
    view._reload_all()
    qtbot.waitUntil(lambda: host.__dict__.get("_tour") is not None)
    tour, bar = host._tour, view.tab_bar
    for i, (_role, name, _tip) in enumerate(TABS):
        tab = QRect(bar.mapTo(host, bar.tabRect(i).topLeft()), bar.tabRect(i).size())
        assert tour._title.text() == name and tour.hole().contains(tab.center())
        assert tour.hole().width() < tab.width() + 30, "that tab, not the whole bar"
        tour.next()
    assert tour._title.text() == "Groups"
    rail = view.group_picker
    assert tour.hole().intersects(QRect(rail.mapTo(host, QPoint(0, 0)), rail.size()))
    tour.end()
    assert GUIDE_TOUR_KEY in host.config.tips_seen
    assert tour_registry.offer(host, "guide", view) is False, "once per profile"


def test_the_last_stops_follow_the_tab_on_screen(host, view):  # noqa: F811
    assert [s.title for s in _stops(view)][4:] == ["Groups"]
    view.tab_bar.setCurrentIndex(WHATS_ON)
    assert [s.title for s in _stops(view)][4:] == ["Find a show", "Regions"]


def test_a_guide_with_no_sources_is_not_toured(host, view):  # noqa: F811
    view._provider_ids = []
    assert tour_registry.offer(host, "guide", view) is False
