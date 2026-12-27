"""Replays in the Sports view: after the live games when asked for, and under a finished one."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from PyQt6.QtGui import QColor

from streamselect.core.epg_utils import fmt_time
from streamselect.core.games.models import GameDB, GameFeedDB
from streamselect.data.areas.sports import SportsArea
from streamselect.gui import theme
from tests.test_sports_view import (  # noqa: F401 (games_db is a fixture)
    LIVE_AT, START, _card, _ink, _near, _settle, _view, games_db)

LATER = LIVE_AT + timedelta(hours=1)


@pytest.fixture
def view(games_db, qapp, owned_widgets):  # noqa: F811
    """Sabres and Stars live; a Utah game over since yesterday with one replay on now and one later."""
    v = _view(games_db, qapp, owned_widgets, LIVE_AT)
    live = next(g for g in v._raw if g.team_a == "Buffalo Sabres")
    done = replace(live, id=900, team_a="Utah Mammoth", team_b="Winnipeg Jets", home="",
                   start_utc=START - timedelta(days=1))
    v._raw.append(done)
    v._raw_replays = [replace(done, id=901, level=3, replay=True, start_utc=LIVE_AT - timedelta(minutes=30)),
                      replace(done, id=902, level=3, replay=True, start_utc=LATER)]
    v._state()["finished_seen"] = ["hockey:NHL:finished"]
    v._state()["folded"] = []
    v._render()
    _settle(qapp)
    return v


def _finished_row(view):
    return next(r for r in view.rows if r.finished and "Utah" in r.game.title)


def test_the_store_hands_over_the_replays_apart_from_the_games(games_db):  # noqa: F811
    with games_db.session_scope() as s:
        game = GameDB(sport="hockey", league="NHL", team_a="A", team_b="B", start_utc=LIVE_AT, level=3, replay=True,
                      collections=1, found_at=LIVE_AT)
        game.feeds = [GameFeedDB(channel_id="a1", source="p1", collection="X", name="A vs B", from_guide=False,
                                 time_from="zone", start_utc=LIVE_AT, counts=True)]
        s.add(game)
    from streamselect.core.games.store import sport_settings
    result = SportsArea(games_db).view_snapshot(sport_settings({}), 2, LIVE_AT)
    assert [g.team_a for g in result[-1]] == ["A"] and not any(g.replay for g in result[0])


def test_replays_come_last_in_grey_without_a_bar_and_only_when_asked_for(view, qapp):
    assert [c.game.replay for c in view.cards] == [False, False]
    counted = view.headers["hockey:league:NHL"].chip.toolTip()
    view.replays_chip.click()
    _settle(qapp)
    assert [c.game.replay for c in view.cards] == [False, False, True]
    card = view.cards[-1]
    assert card.tag.text() == "REPLAY" and card.bar is None and _card(view, "Sabres").bar is not None
    assert _ink(card.tag).saturation() < _ink(_card(view, "Sabres").tag).saturation()
    assert _near(_ink(_card(view, "Sabres").tag), QColor(theme.COLOR_OK), 90)
    assert view.headers["hockey:league:NHL"].chip.toolTip() == counted, "a replay is not a game to come"
    assert view.config.sports_view_state["replays"] is True


def test_a_finished_game_plays_the_replay_that_is_on(view, qapp):
    button = _finished_row(view).replay_button
    assert button.text() == "Replay on now"
    played = []
    view.playRequested.connect(played.append)
    button.click()
    assert played == [view._replays_now[0][0].playable[0].channel_id]


def test_a_finished_game_says_when_its_replay_is_and_lists_its_channels(view, qapp):
    view._raw_replays = view._raw_replays[1:]
    view._render()
    _settle(qapp)
    row = _finished_row(view)
    assert row.replay_button.text().startswith("Replay t") and row.replay_button.text().endswith(fmt_time(LATER))
    line = row.parentWidget()
    parts = [row, row.replay_button, row.bell]
    assert all(a.geometry().right() < b.geometry().left() for a, b in zip(parts, parts[1:])), "nothing overlaps"
    assert line.rect().contains(row.replay_button.geometry())
    row.replay_button.click()
    _settle(qapp)
    assert view.open_list is not None and view.open_list.game.start_utc == LATER
    _finished_row(view).replay_button.click()
    _settle(qapp)
    assert view.open_list is None


def test_teams_that_met_twice_have_the_replay_on_the_later_game_only(view):
    first = replace(view._raw[-1], id=903, start_utc=START - timedelta(days=2))
    view._raw.append(first)
    view._render()
    assert view._replay_of(first) is None and view._replay_of(view._raw[-2]) is not None
