"""Discover's first-time tour for the 1.5 layout (owner, 2026-11-28: urgent next)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication, QMainWindow

from streamselect.core.discovery_engine import ContentCard


@pytest.fixture()
def page(qapp, owned_widgets, tmp_path):
    from streamselect.core.config import Config
    from streamselect.gui.discover_view import DiscoverView
    from streamselect.gui.discover_workers import _ShelfData

    host = owned_widgets.own(QMainWindow())
    host.config = Config(config_dir=tmp_path)
    host.config.discover_zones_seeded = True
    host.config.discover_pinned_shelves = ["recently_added"]
    view = DiscoverView(MagicMock(), host.config, MagicMock())
    host.setCentralWidget(view)
    host.resize(1200, 1400)
    card = ContentCard(channel_id="c", title="T", media_type="movie", thumbnail_url=None, rating=None,
                       year=None, genre=None)
    view._on_shelf_ready(_ShelfData("Recently Added", "recently_added", [card]))
    view._on_shelf_ready(_ShelfData("Watch Later", "user_cat:Watch Later", [], header_only=True))
    view._on_shelf_ready(_ShelfData("Comedy", "genre:Comedy", [], header_only=True))
    view._flush_pending_collapsed()
    view._loading_lbl.hide()
    view._loaded = True                         # ready: a loaded Discover is toured
    host.show()
    for _ in range(6):
        QApplication.processEvents()
    return host, view


def test_the_tour_covers_what_is_on_screen(page):
    from streamselect.gui.discover_tour import _stops
    _host, view = page
    assert [s.title for s in _stops(view)] == [
        "Discover", "Pinned", "An open shelf", "A collapsed shelf", "Find a shelf"]
    assert all(s.target(None) is not None and s.target(None).isVisible() for s in _stops(view))


def test_a_stop_with_nothing_to_point_at_is_left_out(page):
    from streamselect.gui.discover_tour import _stops
    _host, view = page
    view._on_collapse_requested("recently_added")          # no open shelf any more
    for _ in range(4):
        QApplication.processEvents()
    assert "An open shelf" not in [s.title for s in _stops(view)]


def test_it_is_offered_once_per_profile(page):
    from streamselect.gui.discover_tour import DISCOVER_TOUR_KEY, offer_discover_tour
    from streamselect.gui.just_in_time_tips import mark_seen
    host, view = page
    assert offer_discover_tour(view) is True
    mark_seen(host, DISCOVER_TOUR_KEY)
    assert offer_discover_tour(view) is False


def test_every_tour_is_one_row_and_replays_from_the_menu(page, monkeypatch):
    from streamselect.gui import tour_registry
    host, view = page
    assert [t.id for t in tour_registry.tours()] == ["main", "discover", "sports"]
    started = []
    monkeypatch.setattr("streamselect.gui.guided_tour.start_tour", lambda h: started.append("main"))
    tour_registry.replay(host, "main")
    assert started == ["main"]
    host.config.tips_seen = ["discover_tour_1_5"]
    host.discover_view = view
    host.switch_to_discover_view = lambda: started.append("opened")
    tour_registry.replay(host, "discover")
    assert started[-1] == "opened" and "discover_tour_1_5" not in host.config.tips_seen, "shown again"


def test_a_view_not_ready_yet_is_not_toured(page):
    from streamselect.gui import tour_registry
    host, view = page
    view._loaded = False
    assert tour_registry.offer(host, "discover", view) is False
