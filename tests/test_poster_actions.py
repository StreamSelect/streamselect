"""Poster cards: one action table for every grid, and the Not interested button."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from streamselect.core.config import Config
from streamselect.core.discovery_engine import ContentCard
from streamselect.gui import poster_actions
from streamselect.gui.discover_card import _ContentCard
from tests.conftest import destroy_widget


def _card(qapp, **kw):
    data = ContentCard(channel_id="m1", title="A Film", media_type="movie",
                       thumbnail_url=None, rating=None, year=None, **kw)
    return _ContentCard(data, MagicMock(), Config())


def test_a_grid_that_leaves_out_an_action_is_refused(qapp):
    w = _card(qapp)
    try:
        handlers = {a: (lambda *_: None) for a in poster_actions.CARD_SIGNALS}
        del handlers["not_interested"]
        with pytest.raises(ValueError, match="not_interested"):
            poster_actions.wire_card(w, handlers)
    finally:
        destroy_widget(w)


def test_every_grid_names_every_action(qapp):
    from streamselect.gui.discover_browse import _BrowseView
    grid = _BrowseView(MagicMock(), Config())
    try:
        assert set(grid.card_signals()) == set(poster_actions.CARD_SIGNALS)
    finally:
        destroy_widget(grid)


@pytest.mark.parametrize("suppressed", [False, True])
def test_the_button_sets_the_opposite_of_the_titles_state(qapp, suppressed):
    w = _card(qapp, is_rec_suppressed=suppressed)
    got = []
    w.notInterestedToggled.connect(lambda cid, on: got.append((cid, on)))
    try:
        w._ni_btn.click()
        assert got == [("m1", not suppressed)]
    finally:
        destroy_widget(w)


def test_a_set_not_interested_shows_beside_the_bookmark_without_overlapping(qapp):
    w = _card(qapp, is_rec_suppressed=True)
    try:
        assert not w._ni_btn.isHidden(), "kept on screen while set, like a queued bookmark"
        ni, q = w._ni_btn.geometry(), w._queue_btn.geometry()
        assert ni.right() < q.left(), "left of the bookmark"
        assert ni.top() == q.top()
        assert not ni.intersects(q)
    finally:
        destroy_widget(w)


def test_an_unset_not_interested_is_hidden_until_hover(qapp):
    w = _card(qapp)
    try:
        assert w._ni_btn.isHidden()
    finally:
        destroy_widget(w)


def test_marking_offers_undo_and_undo_clears_it():
    host = MagicMock()
    poster_actions.not_interested_with_undo(host, "m1", True)
    host._not_interested.assert_called_once_with("m1", True)
    (label, undo), = host.notification_manager.show.call_args.kwargs["actions"]
    assert label == "Undo"
    undo()
    host._not_interested.assert_called_with("m1", False)


def test_clearing_needs_no_undo():
    host = MagicMock()
    poster_actions.not_interested_with_undo(host, "m1", False)
    host._not_interested.assert_called_once_with("m1", False)
    host.notification_manager.show.assert_not_called()
