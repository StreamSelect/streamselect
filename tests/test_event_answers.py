"""What the user says about a Sports event: "What game is this?", "Mark as finished", the
one menu every Sports card has, and "Your answers" (owner, 2026-12-31).

The user's word beats the app's, changes one game only, never makes one disappear, and can
always be undone.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QDialogButtonBox, QLabel, QMenu, QPushButton

from streamselect.core.games.models import GameDB, GameFeedDB, SportTeamDB
from streamselect.core.special_content import update_channel_special_content
from streamselect.data.layer import Data
from streamselect.data.event_answers import FINISHED, SET, EventAnswer, load_answers
from streamselect.data.event_placing import event_key
from streamselect.data.games_alerts import THIS_EVENT, rule_for
from streamselect.data.games_read import load_games
from tests.conftest import inline_run_data
from tests.library_builder import seed

NOW = datetime(2026, 12, 31, 19, 30)
START = datetime(2026, 12, 31, 19, 0)
WITHIN = timedelta(minutes=15)
CLEVELAND = "Cleveland State vs. Green Bay"
OK = QDialogButtonBox.StandardButton.Ok


def _answer(title=CLEVELAND, kind=SET, start=START, **said) -> EventAnswer:
    return EventAnswer(kind, title, start, NOW, key=event_key(title), **said)


WOMEN = {"sport": "basketball", "league": "NCAAW", "team_a": "Cleveland State", "team_b": "Green Bay"}


@pytest.fixture
def cfg():
    from streamselect.core.config import Config
    return Config()


@pytest.fixture
def library(db):
    names = {
        "cs1": "US (ESPN+ 049) | Cleveland State vs. Green Bay (2026-12-31 19:04:05)",
        "cs2": "US (ESPN+ 050) | CLEVELAND ST vs GREEN BAY (2026-12-31 19:04:10)",
        "nick": "US (ESPN+ 051) | Vikings vs. Green Bay (2026-12-31 19:04:15)",
        "later": "US (ESPN+ 052) | Cleveland State vs. Green Bay (2026-12-31 22:00:15)",
        "miami": "US (ESPN+ 053) | Basketball: Miami vs. NC State (2026-12-31 19:00:20)",
        "nhl": "US (ESPN+ 054) | NHL: Boston Bruins vs. Dallas Stars (2026-12-31 19:00:25)",
    }
    with seed(db) as lib:
        lib.source("p1")
        for cid, name in names.items():
            ch = lib.channel(name, source="p1", media_type="live", id=cid, category="US| ESPN PLUS")
            update_channel_special_content(ch)
            ch.detected_title = name.split(" | ")[1].rsplit(" (2026", 1)[0]
        for team in ("Cleveland State", "Green Bay"):
            lib.session.add(SportTeamDB(league_key="basketball/NCAAB", name=team, first_seen=NOW, last_seen=NOW,
                                        last_in_game=NOW))
        game = GameDB(sport="hockey", league="NHL", team_a="Boston Bruins", team_b="Dallas Stars", start_utc=START,
                      level=1, collections=2, found_at=NOW)
        game.feeds = [GameFeedDB(channel_id="nhl", source="p1", collection="US| ESPN PLUS", name=names["nhl"])]
        lib.session.add(game)
    return db


def _settle(qapp):
    for _ in range(4):
        qapp.processEvents()


@pytest.fixture
def make_view(library, qapp, owned_widgets, cfg):
    from streamselect.gui.sports_view import SportsView

    def make(**state):
        view = SportsView(library, cfg, inline_run_data(library), clock=lambda: NOW)
        owned_widgets.own(view)
        view._state().update(state)
        view.resize(1200, 1400)
        view.show()
        view.on_activate()
        _settle(qapp)
        return view
    return make


def _event_cards(view):
    from streamselect.gui.broadcast_card import BroadcastCard
    return {c.item.title: c for c in view.findChildren(BroadcastCard) if c.isVisible()}


def _game_cards(view):
    return {(c.game.league, c.game.title): c for c in view.cards}


def _menu(view, card, owned_widgets) -> QMenu:
    """The whole menu a right-click on *card* opens, as the host builds it."""
    from PyQt6.QtGui import QContextMenuEvent
    from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
    from streamselect.gui.channel_menu_layouts import SURFACE_LAYOUTS

    asked = []
    view.channelMenuRequested.connect(lambda cid, at: asked.append(cid))
    card.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(3, 3), QPoint(3, 3)))
    ctx = ChannelMenuContext(channel_ids=[asked[-1]], surface="sports_event", media_type="live", channel_name="X")
    ctx.lead = view.menu_lead(asked[-1])
    assert ctx.lead is not None
    return owned_widgets.own(build_channel_menu(ctx, {k: (lambda: None) for k in SURFACE_LAYOUTS["sports_event"]}))


def _texts(menu):
    return [a.text() for a in menu.actions() if a.text()]


def _click(menu, text):
    next(a for a in menu.actions() if a.text() == text).trigger()


# ── one menu ─────────────────────────────────────────────────────────────


def test_every_sports_card_has_the_same_menu(make_view, owned_widgets):
    view = make_view()
    event = _texts(_menu(view, _event_cards(view)[CLEVELAND], owned_widgets))
    game = _texts(_menu(view, _game_cards(view)["NHL", "Boston Bruins vs Dallas Stars"], owned_widgets))
    first = ["Mark as finished", "Nothing showing", "Not this game"]
    assert event[:3] == game[:3] == first
    for text in ("What game is this?…", "Why is this here?…", "Show details", "Play", "Hide this channel everywhere",
                 "Copy channel id"):
        assert text in event and text in game, text
    own = [t for t in event if t not in game]
    assert all("ecord" in t or t.startswith("Alert me") for t in own), (
        f"only the plain recording items and the alerts for its own teams differ: {own}")
    assert "Alert me for every Boston Bruins hockey event" in game


def test_an_events_channel_can_be_reported_and_the_report_taken_back(make_view, owned_widgets, qapp):
    view = make_view()
    card = _event_cards(view)[CLEVELAND]
    first = card.item.channels[0].channel_id
    _click(_menu(view, card, owned_widgets), "Nothing showing")
    _settle(qapp)
    card = _event_cards(view)[CLEVELAND]
    assert card.item.channels[-1].channel_id == first and card.report is None, "listed last, the next one plays"
    card._toggle_others()
    marked = [b for b in card.others.findChildren(QPushButton) if "nothing showing" in b.toolTip()]
    assert len(marked) == 1 and not marked[0].icon().isNull()


def test_a_report_on_the_only_channel_marks_the_card_and_unticks_again(make_view, owned_widgets, qapp):
    view = make_view()
    title = "Miami vs. NC State"
    _click(_menu(view, _event_cards(view)[title], owned_widgets), "Not this game")
    _settle(qapp)
    card = _event_cards(view)[title]
    assert card.report is not None and card.report.isVisible() and card.report.width() > 0
    menu = _menu(view, card, owned_widgets)
    assert next(a for a in menu.actions() if a.text() == "Not this game").isChecked()
    _click(menu, "Not this game")
    _settle(qapp)
    assert _event_cards(view)[title].report is None


def test_finished_takes_the_event_away_and_undoing_brings_it_back(make_view, owned_widgets, library, qapp):
    view = make_view()
    _click(_menu(view, _event_cards(view)[CLEVELAND], owned_widgets), "Mark as finished")
    _settle(qapp)
    assert CLEVELAND not in _event_cards(view)
    assert any(b.text() == CLEVELAND for b in view.findChildren(QPushButton) if b.isVisible()), "the later game stays"
    (answer,) = Data(library).sports.answers()
    assert (answer.kind, answer.name) == (FINISHED, CLEVELAND)
    Data(library).sports.remove_answers([answer.id])
    view.reload()
    _settle(qapp)
    assert CLEVELAND in _event_cards(view)


def test_a_title_does_not_repeat_the_sport_it_is_filed_under(make_view):
    assert "Miami vs. NC State" in _event_cards(make_view())


# ── what game is this? ───────────────────────────────────────────────────


def test_a_full_answer_makes_a_normal_game_with_its_channels_and_alerts(library, make_view, owned_widgets):
    Data(library).sports.save_answers([_answer(detail="Horizon League", **WOMEN)])
    view = make_view()
    assert CLEVELAND not in _event_cards(view)
    card = _game_cards(view)["NCAAW", "Cleveland State vs Green Bay"]
    assert {f.channel_id for f in card.game.playable} == {"cs1", "cs2"}, "every spelling, and not the later game"
    assert any(w.text() == "Horizon League" and w.isVisible() for w in card.findChildren(QLabel))
    data = Data(library)
    data.sports.set_alert(rule_for(THIS_EVENT, card.game), True)
    games, alerts, _history, _records, _unlisted = data.sports.alert_check(["basketball"], view.sports, lambda rules: [], NOW)
    assert [g for g in games if alerts[0].matches(g)], "alerts and recording read the same games"


def test_a_nickname_joins_only_beside_the_other_team(library):
    Data(library).sports.save_answers([_answer(also_a="Vikings", **WOMEN)])
    with library.session_scope(commit=False) as s:
        (game,) = load_games(s, "basketball", set())
        assert {f.channel_id for f in game.playable} == {"cs1", "cs2", "nick"}
        (told,) = load_answers(s)
    assert not told.fits("Vikings vs. Bears", START, WITHIN)
    assert not told.fits(CLEVELAND, START + timedelta(hours=3), WITHIN)


def test_an_answer_without_a_league_labels_the_event_and_keeps_it_on_the_page(library, make_view):
    Data(library).sports.save_answers([_answer(sport="basketball", team_a="Cleveland State", team_b="Green Bay")])
    view = make_view()
    card = _event_cards(view)[CLEVELAND]
    why = view.why_dialog(next(e for e in view._events if e.answer_id))
    assert why.answers["Sport"] == "Basketball You said so." and "Your answer" in why.answers
    assert "Likely" not in " ".join(w.text() for w in card.findChildren(QLabel))


def test_an_answer_in_a_hidden_league_stays_in_sight(library, make_view):
    Data(library).sports.save_answers([_answer(**WOMEN)])
    card = _event_cards(make_view(hidden_leagues=["basketball/NCAAW"]))[CLEVELAND]
    assert any("NCAA (Women's) (hidden in your list)" in w.text() for w in card.findChildren(QLabel))


def test_the_users_word_replaces_the_finders_game_and_undoing_restores_it(library):
    title = "Boston Bruins vs. Dallas Stars"
    data = Data(library)

    def games(sport):
        with library.session_scope(commit=False) as s:
            return [(g.league, g.id > 0, [f.channel_id for f in g.playable]) for g in load_games(s, sport, set())]
    assert games("hockey") == [("NHL", True, ["nhl"])]
    data.sports.save_answers([_answer(title, sport="hockey", league="AHL", team_a="Boston Bruins",
                                      team_b="Dallas Stars")])
    assert games("hockey") == [("AHL", False, ["nhl"])]
    data.sports.remove_answers([data.sports.answers()[0].id])
    assert games("hockey") == [("NHL", True, ["nhl"])]


def test_the_window_starts_from_what_is_known_and_says_what_saving_does(make_view, owned_widgets):
    view = make_view()
    event = next(e for e in view._events if e.title == CLEVELAND and e.start_utc == START)
    d = owned_widgets.own(view.what_game_dialog(event, []))
    assert (d.sport.currentData(), d.league.currentData()) == ("basketball", "")
    assert [b.currentText() for b in d.teams] == ["Cleveland State", "Green Bay"]
    assert "listed under More basketball" in d.effect.text()
    d.league.setCurrentIndex(d.league.findData("NCAAW"))
    assert d.league.currentText() == "NCAA (Women's)" and "normal NCAA (Women's) game" in d.effect.text()
    d.teams[1].setEditText("cleveland state")
    assert not d.buttons.button(OK).isEnabled(), "a team can't play itself"
    d.teams[1].setEditText("Green Bay")
    d.sport.setCurrentIndex(d.sport.findData(""))
    assert not d.buttons.button(OK).isEnabled()


def test_a_game_can_only_be_moved_to_where_it_can_be_seen(make_view, owned_widgets):
    view = make_view(hidden_leagues=["hockey/AHL"])
    game = _game_cards(view)["NHL", "Boston Bruins vs Dallas Stars"].game
    d = owned_widgets.own(view.what_game_dialog(game, []))
    assert d.sport.findData("") == -1 and d.league.findData("") == -1 and d.league.findData("AHL") == -1
    d.teams[0].setEditText("")
    assert not d.buttons.button(OK).isEnabled()


def test_saving_from_the_menu_stores_it_and_it_can_be_undone_there(make_view, library, monkeypatch, qapp):
    from streamselect.gui.what_game_dialog import WhatGameDialog

    view = make_view()

    def choose(dialog):
        dialog.league.setCurrentIndex(dialog.league.findData("NCAAW"))
        return 1
    monkeypatch.setattr(WhatGameDialog, "exec", choose)
    view.ask_what_game(next(e for e in view._events if e.title == CLEVELAND and e.start_utc == START))
    _settle(qapp)
    card = _game_cards(view)["NCAAW", "Cleveland State vs Green Bay"]
    (answer,) = Data(library).sports.answers()
    assert answer.was == "Likely basketball · men's or women's?" and answer.channels == 2

    def undo(dialog):
        dialog._undo()
        return 1
    monkeypatch.setattr(WhatGameDialog, "exec", undo)
    view.ask_what_game(card.game)
    _settle(qapp)
    assert not Data(library).sports.answers() and CLEVELAND in _event_cards(view)


# ── your answers ─────────────────────────────────────────────────────────


@pytest.fixture
def answers_window(library, qapp, owned_widgets):
    from streamselect.gui.event_answers_dialog import EventAnswersDialog

    Data(library).sports.save_answers([
        _answer(detail="Horizon League", **WOMEN), _answer("Dog Show", FINISHED),
        _answer("Old A vs. Old B", start=START - timedelta(days=90), sport="hockey", league="NHL",
                team_a="Old A", team_b="Old B")])
    window = owned_widgets.own(EventAnswersDialog(inline_run_data(library)))
    window.show()
    _settle(qapp)
    return window


def test_your_answers_are_searchable_long_after_the_game(answers_window):
    w = answers_window
    assert len([r for r in w.rows if r.isVisible()]) == 3
    w.search.setText("horizon")
    (row,) = [r for r in w.rows if r.isVisible()]
    assert row.text.text() == "Cleveland State vs. Green Bay: Basketball · NCAA (Women's) · Horizon League"
    assert row.button.mapTo(w, QPoint(row.button.width(), 0)).x() <= w.width()
    w.search.setText("old b")
    assert [r.answer.team_a for r in w.rows if r.isVisible()] == ["Old A"]
    w.search.setText("nothing like it")
    assert w.message.isVisible() and "Nothing matches" in w.message.text()


def test_an_undo_works_at_once_and_can_be_put_back(answers_window, library):
    w = answers_window
    changed = []
    w.changed.connect(lambda: changed.append(True))
    row = next(r for r in w.rows if r.answer.kind == FINISHED)
    row.button.click()
    assert len(Data(library).sports.answers()) == 2 and row.button.text() == "Put back" and changed
    row.button.click()
    assert len(Data(library).sports.answers()) == 3 and row.button.text() == "Undo"
    row.button.click()
    assert len(Data(library).sports.answers()) == 2, "one put back can be undone again"


def test_undo_all_takes_only_what_the_search_lists(answers_window, library):
    w = answers_window
    w.search.setText("vs.")
    assert w.undo_all.text() == "Undo all 2"
    w.undo_all.click()
    assert [a.name for a in Data(library).sports.answers()] == ["Dog Show"]


def test_settings_opens_them_and_tells_the_page(qapp, owned_widgets, library, monkeypatch):
    from streamselect.gui.event_answers_dialog import EventAnswersDialog
    from streamselect.gui.settings_sports_tab import SportsSettingsPage

    page = owned_widgets.own(SportsSettingsPage(run_data=inline_run_data(library)))
    told = []
    page.answersChanged.connect(lambda: told.append(True))
    monkeypatch.setattr(EventAnswersDialog, "exec", lambda self: self.changed.emit())
    page.answers_button.click()
    assert told and not owned_widgets.own(SportsSettingsPage()).answers_button.isEnabled()
