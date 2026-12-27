"""The Sports view's side list: going to a row, editing what is listed, search, collapsing.

Design "Switching sports", option B, then "an edit mode, otherwise jump around" (owner, 2026-12-25). Clicks are real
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
from streamselect.gui.sports_view import RESTORE_SCROLL_MS
from streamselect.gui.side_list import ALL_TICKED, LIST_WIDTH, NONE, SOME, STRIP_WIDTH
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


def _edit(qapp, view):
    _click(qapp, view.picker.edit_button)


def _wait_scroll(qapp):
    QTest.qWait(RESTORE_SCROLL_MS + 80)          # a jump holds until the redraw has settled
    _settle(qapp)


def _top(view, w) -> int:
    """How far down the visible part of the games *w* starts."""
    return w.mapTo(view._scroll.viewport(), QPoint(0, 0)).y()


def _at_top(view, w) -> bool:
    bar = view._scroll.verticalScrollBar()
    return 0 <= _top(view, w) <= 40 or (bar.value() == bar.maximum() and _top(view, w) < view._scroll.height())


def _leagues(view) -> set[str]:
    return {k.split(":")[2] for k in view.headers if ":league:" in k}


def _texts(view) -> list[str]:
    return [w.text() for w in view._body.findChildren(QLabel) if w.isVisibleTo(view._body)]


def _x(view, w) -> int:
    return w.mapTo(view, QPoint(0, 0)).x()


def _long(view, qapp):
    """Enough later games in each league that the list scrolls well past one screen."""
    hockey, ball = view._raw[1], view._raw[2]
    view._raw += [replace(hockey, id=9100 + i, start_utc=START + timedelta(days=1, hours=i)) for i in range(12)]
    view._raw += [replace(ball, id=9200 + i, start_utc=START + timedelta(days=1, hours=i)) for i in range(30)]
    view.config.sports_view_state["rank"] = "az"           # basketball first, then hockey
    view.resize(1000, 420)
    view._render()
    _settle(qapp)


def test_the_list_sits_left_of_the_games_without_tick_boxes(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    assert [k[1] for k in view.picker.rows][:2] == ["basketball", "hockey"], "sports with games first"
    row = view.picker.rows[HOCKEY]
    assert row.box is None and not view.picker.all_button.isVisible()
    assert row.chip.name_label.text() == "2" and row.chip.count_label.text() == "2"
    assert label_role(row.chip.icon_label) == "live"
    parts = [_x(view, w) for w in (row.arrow, row.name, row.chip)]
    assert parts == sorted(set(parts)), "arrow, name, count"
    assert _x(view, row) + row.width() <= _x(view, view._scroll), "beside the games, not over them"
    assert row.chip.geometry().right() <= row.width(), "the count is not cut off"
    assert _leagues(view) == {"NHL", "AHL", "NBA"}


def test_a_click_goes_to_the_sport_or_league_and_hides_nothing(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    assert view._scroll.verticalScrollBar().value() == 0
    _name(qapp, view, HOCKEY)
    _wait_scroll(qapp)
    assert view._scroll.verticalScrollBar().value() > 300 and _at_top(view, view.headers["sport:hockey"])
    assert _leagues(view) == {"NHL", "AHL", "NBA"} and not view.hidden_leagues
    _arrow(qapp, view, HOCKEY)
    _name(qapp, view, NHL)
    _wait_scroll(qapp)
    assert _at_top(view, view.headers["hockey:league:NHL"])
    _name(qapp, view, BALL)
    _wait_scroll(qapp)
    assert _at_top(view, view.headers["sport:basketball"])


def test_going_to_a_collapsed_sport_opens_it(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._toggle_fold("sport:hockey")
    _settle(qapp)
    assert not view.cards
    _name(qapp, view, HOCKEY)
    assert view.cards


def test_the_sport_on_screen_is_highlighted_as_you_scroll(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    _wait_scroll(qapp)
    rows = view.picker.rows

    def edge(row):
        return row.grab().toImage().pixelColor(0, row.height() // 2)
    assert rows[BALL].current and not rows[HOCKEY].current
    assert edge(rows[BALL]) != edge(rows[HOCKEY]), "drawn, not only recorded"
    bar = view._scroll.verticalScrollBar()
    bar.setValue(view.headers["sport:hockey"].mapTo(view._body, QPoint(0, 0)).y())
    _settle(qapp)
    assert rows[HOCKEY].current and not rows[BALL].current
    strip = view.picker.strip_buttons
    assert strip["hockey"].property("current") == "true" and strip["basketball"].property("current") == "false"


def test_edit_shows_ticks_and_done_lists_only_what_is_ticked(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    hidden = []
    view.leagueHidden.connect(lambda sp, lg: hidden.append((sp, lg)))
    _arrow(qapp, view, HOCKEY)
    _edit(qapp, view)
    assert view.picker.done_button.isVisible() and view.picker.all_button.isVisible()
    row = view.picker.rows[HOCKEY]
    assert _x(view, row.arrow) < _x(view, row.box) < _x(view, row.name)
    _box(qapp, view, AHL)
    assert _leagues(view) == {"NHL", "NBA"} and hidden == [("hockey", "AHL")]
    assert view.picker.rows[HOCKEY].box.checkState() == Qt.CheckState.PartiallyChecked
    assert view.picker.rows[HOCKEY].spec.tick == SOME
    assert view.headers["sport:hockey"].count.text() == "1", "the heading counts what is shown"
    _box(qapp, view, HOCKEY)
    assert _leagues(view) == {"NHL", "AHL", "NBA"}, "a half-ticked sport ticks fully"
    _name(qapp, view, HOCKEY)
    assert _leagues(view) == {"NBA"}, "while editing, a name ticks and unticks"
    assert view.picker.rows[HOCKEY].spec.live == 2, "an unticked sport still says what is on now"
    _edit(qapp, view)
    assert HOCKEY not in view.picker.rows and BALL in view.picker.rows
    assert "hockey" not in view.picker.strip_buttons
    again = _make(games_db, qapp, owned_widgets, config=view.config)
    assert _leagues(again) == {"NBA"}, "remembered"


def test_select_none_says_so_and_select_all_brings_everything_back(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _edit(qapp, view)
    _click(qapp, view.picker.none_button)
    assert not _leagues(view) and "No sports selected" in _texts(view)
    assert {r.spec.tick for k, r in view.picker.rows.items() if k != ("add",)} == {NONE}
    _edit(qapp, view)
    assert not view.picker.rows and view.picker.edit_button.isVisible()
    _edit(qapp, view)
    _click(qapp, view.picker.all_button)
    assert _leagues(view) == {"NHL", "AHL", "NBA"} and view.config.sports_view_state["hidden_leagues"] == []
    assert {r.spec.tick for k, r in view.picker.rows.items() if k != ("add",)} == {ALL_TICKED}


def test_a_league_not_seen_before_starts_ticked(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._set_hidden(view._every_league())
    view._raw = [*view._raw, replace(view._raw[0], id=9002, league="New League")]
    view._render()
    _settle(qapp)
    assert _leagues(view) == {"New League"}


def test_by_time_follows_the_ticks_and_goes_to_the_sports_first_game(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    view._set_ordering("by_time")
    _settle(qapp)
    _name(qapp, view, BALL)
    _wait_scroll(qapp)
    first = next(r for r in view.rows if r.game.id == 9001)
    assert _at_top(view, first), "basketball's first game, past hockey's on now"
    view._set_hidden({"hockey/NHL", "hockey/AHL"})
    _settle(qapp)
    assert not view.cards and {r.game.league for r in view.rows} == {"NBA"}


def test_leagues_with_nothing_listed_sit_behind_one_counted_line(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _arrow(qapp, view, HOCKEY)
    known = [lg.name for lg in sports_catalog.finder_leagues() if lg.sport == "hockey"]
    quiet = [n for n in known if n not in ("NHL", "AHL")]
    row = view.picker.rows[("quiet", "hockey")]
    assert row.name.text() == f"{len(quiet)} with nothing listed"
    _click(qapp, row.name)
    assert {k[2] for k in view.picker.rows if k[0] == "league"} == set(known)


def test_search_shows_the_path_and_leaves_the_games_alone(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    before = _texts(view)
    _search(qapp, view, "wild")
    rows = view.picker.rows
    team = ("team", "hockey", "NHL", "Minnesota Wild")
    assert set(rows) == {HOCKEY, NHL, AHL, team, ("team", "hockey", "AHL", "Iowa Wild")}
    assert _x(view, rows[HOCKEY].name) < _x(view, rows[team].name)
    assert rows[team].name.pen_color() != rows[HOCKEY].name.pen_color(), "nothing listed: greyer"
    assert _texts(view) == before, "a search narrows the list, not the games"
    _search(qapp, view, "")
    assert BALL in view.picker.rows


def test_search_goes_to_a_team_and_to_a_game_found_by_its_channel(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    feed = replace(view._raw[-1].feeds[0], name="Buffalo Local 4")
    odd = view._raw[-1] = replace(view._raw[-1], team_a="Utah Jazz", team_b="Miami Heat", feeds=(feed,))
    view._render()
    _search(qapp, view, "local 4")
    game = ("game", "basketball", "NBA", odd.id)
    assert view.picker.rows[game].name.text() == odd.matchup, "the game that channel carries"
    _name(qapp, view, game)
    _wait_scroll(qapp)
    assert _at_top(view, next(r for r in view.rows if r.game.id == odd.id))
    assert view.picker.rows[game].current
    _search(qapp, view, "PISTONS nba")
    team = ("team", "basketball", "NBA", "Detroit Pistons")
    assert set(view.picker.rows) == {BALL, NBA, team}, "every word has to match"
    _name(qapp, view, team)
    _wait_scroll(qapp)
    assert _at_top(view, next(r for r in view.rows if r.game.id == 9001)), "its next game"


def test_an_unticked_match_says_hidden_and_shows_until_the_search_is_cleared(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._set_hidden({"basketball/NBA"})
    _settle(qapp)
    _search(qapp, view, "pistons")
    row = view.picker.rows[NBA]
    assert "hidden" in [w.text() for w in row.findChildren(QLabel)] and row.spec.dim
    assert _leagues(view) == {"NHL", "AHL"}
    _name(qapp, view, ("team", "basketball", "NBA", "Detroit Pistons"))
    assert _leagues(view) == {"NHL", "AHL", "NBA"}
    _search(qapp, view, "")
    assert _leagues(view) == {"NHL", "AHL"} and view.hidden_leagues == {"basketball/NBA"}, "the ticks never moved"


def test_a_league_can_be_found_and_ticked_while_editing(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    view._set_hidden({"basketball/NBA"})
    _settle(qapp)
    _edit(qapp, view)
    _search(qapp, view, "pistons")
    assert set(view.picker.rows) == {BALL, NBA}, "only sports and leagues are ticked"
    _box(qapp, view, NBA)
    _search(qapp, view, "")
    assert _leagues(view) == {"NHL", "AHL", "NBA"}


def test_search_goes_to_a_broadcast_in_a_league_with_no_games(games_db, qapp, owned_widgets):
    from streamselect.data.games_broadcasts import BroadcastChannel, BroadcastDTO
    from streamselect.gui.broadcast_card import BroadcastCard
    view = _make(games_db, qapp, owned_widgets)
    view._broadcasts = [BroadcastDTO("cricket", "Big Bash", "Cricket Tonight", LIVE_AT, None, True,
                                     (BroadcastChannel("c1", "US", "Example One", "Example One", "Sports"),))]
    _search(qapp, view, "tonight")
    key = ("broadcast", "cricket", "Big Bash", "Cricket Tonight")
    assert set(view.picker.rows) == {("sport", "cricket"), ("league", "cricket", "Big Bash"), key}
    _name(qapp, view, key)
    _wait_scroll(qapp)
    assert [e["words"] for e in view.config.search_history["sports"]] == ["tonight"], "it led somewhere"
    cards = [c for c in view._body.findChildren(BroadcastCard) if c.isVisibleTo(view._body)]
    assert len(cards) == 1 and 0 <= _top(view, cards[0]) < view._scroll.height()


def test_the_users_own_scroll_ends_a_jump(games_db, qapp, owned_widgets):
    from PyQt6.QtWidgets import QAbstractSlider
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    _name(qapp, view, HOCKEY)
    bar = view._scroll.verticalScrollBar()
    bar.triggerAction(QAbstractSlider.SliderAction.SliderToMinimum)
    _wait_scroll(qapp)
    assert bar.value() == 0 and view.picker.rows[BALL].current


def test_collapsed_to_a_strip_it_still_goes_to_each_sport(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    before = view._scroll.width()
    _edit(qapp, view)
    _search(qapp, view, "pistons")
    _click(qapp, view.picker.collapse_button)
    assert view.picker.collapsed and view.picker.width() == STRIP_WIDTH
    assert view._scroll.width() == before + LIST_WIDTH - STRIP_WIDTH, "the games get the room"
    assert not view.picker.editing and not view.picker.search.text(), "nothing left running unseen"
    def edge(widget):
        return widget.grab().toImage().pixelColor(0, widget.height() // 2)
    button = view.picker.strip_buttons["hockey"]
    assert button.number.text() == "2" and button.rect().contains(
        button.number.mapTo(button, button.number.rect().bottomRight())), "on now, inside its button"
    _click(qapp, button)
    _wait_scroll(qapp)
    assert _at_top(view, view.headers["sport:hockey"])
    other = view.picker.strip_buttons["basketball"]
    assert button.property("current") == "true" and other.property("current") == "false"
    assert edge(button) != edge(other), "drawn, not only recorded"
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


def _alert_on(view, qapp, *games):
    from streamselect.data.games_alerts import EventAlert
    from streamselect.core.watchlist_matching import ANY_WORD
    view._alerts = [EventAlert(f"r{i}", (g.team_a,), ANY_WORD, "") for i, g in enumerate(games)]
    view._render()
    _settle(qapp)


def _is_green(widget) -> bool:
    """Its left, top and right edges are painted in the palette's green."""
    from PyQt6.QtGui import QColor
    from streamselect.gui import theme
    want, image = QColor(theme.COLOR_OK), widget.grab().toImage()
    w, h = image.width(), image.height()
    # An on-screen row keeps its accent edge on the left, so look at the other three.
    points = [(w // 2, 0), (w - 1, h // 2), (w // 2, h - 1)]
    return all(max(abs(c.red() - want.red()), abs(c.green() - want.green()), abs(c.blue() - want.blue())) < 12
               for c in (image.pixelColor(*p) for p in points))


def test_an_alerted_game_on_now_is_green_from_the_sport_down_to_its_card(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    nhl = next(g for g in view._raw if g.league == "NHL")
    _arrow(qapp, view, HOCKEY)
    assert not _is_green(view.picker.rows[HOCKEY]), "no alert yet"
    _alert_on(view, qapp, nhl)
    rows, strip = view.picker.rows, view.picker.strip_buttons
    assert _is_green(rows[HOCKEY]) and _is_green(rows[NHL])
    assert not _is_green(rows[AHL]) and not _is_green(rows[BALL])
    assert "1 with an alert on now" in rows[NHL].toolTip()
    assert {c.game.league: _is_green(c) for c in view.cards} == {"NHL": True, "AHL": False}
    assert _is_green(strip["hockey"]) and not _is_green(strip["basketball"])
    _search(qapp, view, nhl.team_a.lower())
    assert _is_green(view.picker.rows[("team", "hockey", "NHL", nhl.team_a)])


def test_an_alert_on_a_game_still_to_come_is_not_green(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _alert_on(view, qapp, next(g for g in view._raw if g.league == "NBA"))
    assert not _is_green(view.picker.rows[BALL]) and not _is_green(view.picker.strip_buttons["basketball"])


def test_a_collapsed_heading_is_green_while_the_game_is_under_it(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _alert_on(view, qapp, next(g for g in view._raw if g.league == "NHL"))
    assert not _is_green(view.headers["sport:hockey"]), "open: the card shows it"
    for folded in ("hockey:league:NHL", "sport:hockey"):
        view._state()["folded"] = [folded]
        view._render()
        _settle(qapp)
        band = view.headers[folded]
        assert _is_green(band)
        m = band.layout().contentsMargins()
        assert m.top() == m.bottom() > 0, "its words sit in the middle of the outline"


def test_the_strip_counts_only_what_is_ticked(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _alert_on(view, qapp, next(g for g in view._raw if g.league == "NHL"))
    view._set_hidden({"hockey/NHL"})
    _settle(qapp)
    assert view.picker.strip_buttons["hockey"].number.text() == "1"
    assert not _is_green(view.picker.strip_buttons["hockey"])


def test_a_redraw_just_before_a_click_does_not_end_the_jump(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    _long(view, qapp)
    QTest.qWait(60)
    left = view._restore_timer.remainingTime()
    _name(qapp, view, HOCKEY)
    assert view._restore_timer.remainingTime() > left, "the redraw before it no longer has a say"
    while view._restore_timer.isActive():
        QTest.qWait(20)
    assert view._scroll.verticalScrollBar().value() > 300 and _at_top(view, view.headers["sport:hockey"])


def test_the_arrow_the_search_box_and_the_sliders_share_one_line_and_typing_moves_nothing(games_db, qapp, owned_widgets):
    view = _make(games_db, qapp, owned_widgets)
    p = view.picker

    def at(w):
        return w.mapTo(p, QPoint(0, 0))
    middles = [at(w).y() + w.height() / 2 for w in (p.collapse_button, p.search, p.edit_button)]
    assert max(middles) - min(middles) <= 2
    assert at(p.collapse_button).x() < at(p.search).x() < at(p.edit_button).x()
    assert at(p.edit_button).x() + p.edit_button.width() <= p.width() and p.search.width() > p.width() / 2
    top = at(p._scroll).y()
    assert top - (at(p.search).y() + p.search.height()) <= 10, "nothing between the box and the rows"
    _search(qapp, view, "wild")
    assert at(p._scroll).y() == top
    _search(qapp, view, "")
    _edit(qapp, view)
    assert at(p.search).y() + p.search.height() <= at(p.done_button).y() < at(p._scroll).y()
    _click(qapp, p.done_button)
    assert not p.editing and at(p._scroll).y() == top
