"""The Sports view's side list: ticks, one-click flipping, search, collapsing.

Design "Switching sports", option B final (owner, 2026-12-25). Clicks are real
mouse clicks on the drawn rows; the outcome checked is what the game list shows.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel

from streamselect.core import sports_catalog
from streamselect.core.games.store import refresh_games
from streamselect.gui.icon_utils import label_role
from streamselect.gui.sports_picker import ALL_TICKED, LIST_WIDTH, NONE, SOME, STRIP_WIDTH
from tests.conftest import inline_run_data
from tests.test_game_finder import NOW, START, _seed_db

LIVE_AT = START + timedelta(minutes=70)
HOCKEY, NHL, AHL = ("sport", "hockey"), ("league", "hockey", "NHL"), ("league", "hockey", "AHL")
BALL, NBA = ("sport", "basketball"), ("league", "basketball", "NBA")


@pytest.fixture
def games_db(db):
    _seed_db(db)
    refresh_games(db, NOW)
    return db


def _settle(qapp):
    for _ in range(4):
        qapp.processEvents()


def _make(db, qapp, owned_widgets, config=None, width=1000):
    """The stored NHL games, one of them moved to the AHL, plus an NBA game to come."""
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView
    view = owned_widgets.own(SportsView(db, config or Config(), inline_run_data(db), clock=lambda: LIVE_AT))
    view.resize(width, 800)
    view.show()
    view.on_activate()
    a, b = sorted(view._raw, key=lambda g: g.title)[:2]
    ball = replace(b, id=9001, sport="basketball", league="NBA", team_a="Chicago Bulls",
                   team_b="Detroit Pistons", start_utc=START + timedelta(hours=5))
    view._raw = [replace(a, league="AHL"), b, ball]
    view._teams = {"hockey/NHL": ["Minnesota Wild", b.team_a], "hockey/AHL": ["Iowa Wild"]}
    view._render()
    _settle(qapp)
    return view


def _click(qapp, widget, pos=None):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=pos or widget.rect().center())
    _settle(qapp)


def _name(qapp, view, key):
    _click(qapp, view.picker.rows[key].name)


def _arrow(qapp, view, key):
    _click(qapp, view.picker.rows[key].arrow)


def _box(qapp, view, key):
    box = view.picker.rows[key].box
    _click(qapp, box, QPoint(8, box.height() // 2))


def _search(qapp, view, text):
    view.picker.search.setText(text)
    view.picker.search._emit_filter_changed()        # the pause in typing
    _settle(qapp)


def _leagues(view) -> set[str]:
    return {k.split(":")[2] for k in view.headers if ":league:" in k}


def _texts(view) -> list[str]:
    return [w.text() for w in view._body.findChildren(QLabel) if w.isVisibleTo(view._body)]


def _x(view, w) -> int:
    return w.mapTo(view, QPoint(0, 0)).x()


def test_the_list_sits_left_of_the_games_with_every_sport_ticked(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    assert [k[1] for k in view.picker.rows][:2] == ["basketball", "hockey"], "sports with games first"
    assert {r.spec.tick for r in view.picker.rows.values()} == {ALL_TICKED}
    row = view.picker.rows[HOCKEY]
    assert row.chip.name_label.text() == "2" and row.chip.count_label.text() == "2"
    assert label_role(row.chip.icon_label) == "live"
    parts = [_x(view, w) for w in (row.arrow, row.box, row.name, row.chip)]
    assert parts == sorted(set(parts)), "arrow, tick box, name, count"
    assert _x(view, row) + row.width() <= _x(view, view._scroll), "beside the games, not over them"
    assert row.chip.geometry().right() <= row.width(), "the count is not cut off"
    assert _leagues(view) == {"NHL", "AHL", "NBA"}


def test_a_name_shows_only_that_sport_or_league(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _name(qapp, view, BALL)
    assert _leagues(view) == {"NBA"} and "sport:hockey" not in view.headers
    assert view.picker.rows[HOCKEY].spec.tick == NONE and view.picker.rows[BALL].spec.tick == ALL_TICKED
    assert view.picker.rows[HOCKEY].spec.live == 2, "an unticked sport still says what is on now"
    _name(qapp, view, HOCKEY)
    assert _leagues(view) == {"NHL", "AHL"}, "one click flips to another sport"
    _arrow(qapp, view, HOCKEY)
    _name(qapp, view, NHL)
    assert _leagues(view) == {"NHL"} and view.picker.rows[HOCKEY].spec.tick == SOME
    assert view.picker.rows[HOCKEY].box.checkState() == Qt.CheckState.PartiallyChecked


def test_a_name_opens_a_sport_that_was_collapsed(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._toggle_fold("sport:hockey")
    _settle(qapp)
    assert not view.cards
    _name(qapp, view, HOCKEY)
    assert view.cards, "asked for by name, its games show"


def test_ticks_add_and_remove_and_are_remembered(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    hidden = []
    view.leagueHidden.connect(lambda sp, lg: hidden.append((sp, lg)))
    _arrow(qapp, view, HOCKEY)
    _box(qapp, view, AHL)
    assert _leagues(view) == {"NHL", "NBA"} and hidden == [("hockey", "AHL")]
    assert view.config.sports_view_state["hidden_leagues"] == ["hockey/AHL"]
    assert view.headers["sport:hockey"].count.text() == "1", "the heading counts what is shown"
    _box(qapp, view, HOCKEY)
    assert _leagues(view) == {"NHL", "AHL", "NBA"}, "a half-ticked sport ticks fully"
    _box(qapp, view, HOCKEY)
    assert _leagues(view) == {"NBA"}
    again = _make(games_db, qapp, owned_widgets, config=view.config)
    assert _leagues(again) == {"NBA"} and AHL in again.picker.rows, "ticks and the open sport are remembered"


def test_select_none_says_so_and_select_all_brings_everything_back(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _click(qapp, view.picker.none_button)
    assert not _leagues(view) and "No sports selected" in _texts(view)
    assert {r.spec.tick for r in view.picker.rows.values()} == {NONE}
    _click(qapp, view.picker.all_button)
    assert _leagues(view) == {"NHL", "AHL", "NBA"}
    assert view.config.sports_view_state["hidden_leagues"] == []


def test_a_league_not_seen_before_starts_ticked(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _click(qapp, view.picker.none_button)
    view._raw = [*view._raw, replace(view._raw[0], id=9002, league="New League")]
    view._render()
    _settle(qapp)
    assert _leagues(view) == {"New League"}


def test_by_time_follows_the_ticks(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._toggle_order()
    _name(qapp, view, BALL)
    assert not view.cards, "both hockey games are on now; neither shows"
    assert len(view.rows) == 1 and "Chicago Bulls" in view.rows[0].text()


def test_leagues_with_nothing_listed_sit_behind_one_counted_line(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _arrow(qapp, view, HOCKEY)
    known = [lg.name for lg in sports_catalog.finder_leagues() if lg.sport == "hockey"]
    quiet = [n for n in known if n not in ("NHL", "AHL")]
    row = view.picker.rows[("quiet", "hockey")]
    assert row.name.text() == f"{len(quiet)} with nothing listed"
    _click(qapp, row.name)
    assert {k[2] for k in view.picker.rows if k[0] == "league"} == set(known)


def test_search_shows_the_path_to_teams_with_no_games(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _click(qapp, view.picker.none_button)
    _search(qapp, view, "wild")
    rows = view.picker.rows
    assert set(rows) == {HOCKEY, NHL, AHL, ("team", "hockey", "NHL", "Minnesota Wild"),
                         ("team", "hockey", "AHL", "Iowa Wild")}
    assert all(r.box is None for r in rows.values()), "no tick boxes while searching"
    team = rows[("team", "hockey", "NHL", "Minnesota Wild")]
    assert _x(view, rows[HOCKEY].name) < _x(view, team.name) and _x(view, rows[NHL].name) < _x(view, team.name)
    assert team.name.pen_color() != rows[HOCKEY].name.pen_color(), "nothing listed: greyer"
    assert "No games listed for “wild” right now" in _texts(view)
    assert not view.picker.all_button.isVisible() and view.picker.searching_label.isVisible()
    _search(qapp, view, "")
    assert "No sports selected" in _texts(view), "the ticks are as they were"


def test_search_finds_games_in_unticked_sports_by_team_and_by_channel(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    feed = replace(view._raw[1].feeds[0], name="Pistons Local 4")
    view._raw[1] = replace(view._raw[1], feeds=(feed,))
    _name(qapp, view, HOCKEY)
    _search(qapp, view, "PISTONS")
    assert _leagues(view) == {"NBA", "NHL"}, "an unticked sport's team, and a game a matching channel carries"
    team = ("team", "basketball", "NBA", "Detroit Pistons")
    _name(qapp, view, team)
    assert _leagues(view) == {"NBA"} and view.picker.rows[team].spec.picked
    assert NHL in view.picker.rows, "narrowing keeps the other results listed"
    _name(qapp, view, team)
    assert _leagues(view) == {"NBA", "NHL"}
    _search(qapp, view, "pistons nba")
    assert _leagues(view) == {"NBA"}, "every word has to match"


def test_search_opens_collapsed_sections_without_forgetting_them(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._toggle_fold("sport:hockey")
    _settle(qapp)
    _search(qapp, view, "hockey")
    assert view.cards, "a match is never behind a collapsed heading"
    _search(qapp, view, "")
    assert not view.cards and "sport:hockey" in view._folded()


def test_a_broadcast_is_found_even_in_a_league_with_no_games(games_db, qapp, owned_widgets):
    from streamselect.data.games_broadcasts import BroadcastChannel, BroadcastDTO
    view = _make(games_db, qapp, owned_widgets)
    view._broadcasts = [BroadcastDTO("cricket", "Big Bash", "Cricket Tonight", LIVE_AT, None, True,
                                     (BroadcastChannel("c1", "US", "Example One", "Example One", "Sports"),))]
    _search(qapp, view, "tonight")
    assert set(view.picker.rows) == {("sport", "cricket"), ("league", "cricket", "Big Bash")}
    assert any("Cricket Tonight" in w.toolTip() + getattr(w, "text", str)()
               for w in view._body.findChildren(QLabel))


def test_collapsed_to_a_strip_it_still_switches_sports(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    before = view._scroll.width()
    _search(qapp, view, "pistons")
    _click(qapp, view.picker.collapse_button)
    assert view.picker.collapsed and view.picker.width() == STRIP_WIDTH
    assert view._scroll.width() == before + LIST_WIDTH - STRIP_WIDTH, "the games get the room"
    assert _leagues(view) == {"NHL", "AHL", "NBA"}, "no search is left running unseen"
    button = view.picker.strip_buttons["hockey"]
    assert button.number.text() == "2" and button.rect().contains(
        button.number.mapTo(button, button.number.rect().bottomRight())), "on now, inside its button"
    _click(qapp, view.picker.strip_buttons["basketball"])
    assert _leagues(view) == {"NBA"}
    assert view.picker.strip_buttons["basketball"].styleSheet() != view.picker.strip_buttons["hockey"].styleSheet()
    again = _make(games_db, qapp, owned_widgets, config=view.config)
    assert again.picker.collapsed, "remembered"
    _click(qapp, again.picker.find_button)
    assert not again.picker.collapsed


def test_a_narrow_window_collapses_it_without_remembering(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets, width=600)
    assert view.picker.collapsed
    _click(qapp, view.picker.open_button)
    assert not view.picker.collapsed, "it can still be opened there"
    view.resize(1000, 800)
    _settle(qapp)
    view.resize(600, 800)
    _settle(qapp)
    assert view.picker.collapsed
    view.resize(1000, 800)
    _settle(qapp)
    assert not view.picker.collapsed and "picker_collapsed" not in view.config.sports_view_state


def test_the_minute_redraw_keeps_the_rows_and_the_typed_text(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    row = view.picker.rows[HOCKEY]
    view._raw = view._raw[1:]
    view._render()
    _settle(qapp)
    assert view.picker.rows[HOCKEY] is row and row.chip.count_label.text() == "1", "updated in place"
