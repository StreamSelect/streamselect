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
        assert w._ni_btn.isChecked() is (not suppressed), "the click shows it took"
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
    host.data.user_state.not_interested_versions.return_value = ["m2"]   # another version has it
    poster_actions.not_interested_with_undo(host, "m1", False)
    host._not_interested.assert_called_once_with("m2", False)
    host.notification_manager.show.assert_not_called()


def _bg(btn):
    """The colour painted at the button's corner, inside its rounded edge."""
    btn.resize(btn.size())
    return btn.grab().toImage().pixelColor(btn.width() // 2, 2).name()


def test_a_queued_title_shows_a_filled_bookmark_that_differs_from_an_unqueued_one(qapp):
    on, off = _card(qapp, in_queue=True), _card(qapp)
    try:
        assert not on._queue_btn.isHidden(), "a queued title keeps its bookmark on screen"
        assert on._queue_btn.isChecked() and not off._queue_btn.isChecked()
        assert on._queue_btn.toolTip() == "Remove from Watch Queue"
        assert _bg(on._queue_btn) != _bg(off._queue_btn), "the on state is painted, not only stored"
        assert on._queue_btn.icon().cacheKey() != off._queue_btn.icon().cacheKey(), \
            "solid vs outline bookmark: the state is never colour alone"
    finally:
        destroy_widget(on)
        destroy_widget(off)


def test_clicking_the_bookmark_shows_it_took_at_once(qapp):
    w = _card(qapp)
    got = []
    w.queueToggleRequested.connect(got.append)
    try:
        w._queue_btn.click()
        assert got == ["m1"]
        assert w._queue_btn.isChecked() and w._queue_btn.toolTip() == "Remove from Watch Queue"
        w._queue_btn.click()
        assert not w._queue_btn.isChecked()
    finally:
        destroy_widget(w)


def test_a_lit_bookmark_takes_off_whichever_versions_are_queued():
    host = MagicMock()
    host.data.queue.remove_title.return_value = ["m2", "m3"]
    poster_actions.toggle_queued(host, "m1")
    host._on_details_queue_toggle.assert_not_called()
    assert [c.args for c in host._remove_sidebar_row.call_args_list] == [("queue", "m2"), ("queue", "m3")]
    host.data.queue.remove_title.return_value = []
    poster_actions.toggle_queued(host, "m1")
    host._on_details_queue_toggle.assert_called_once_with("m1")
