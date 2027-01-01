"""Tournaments in Sports: World Juniors, and any league or tournament typed by the user.

Listings of a tournament often name it and never the teams ("Live: 2027 IIHF World Junior
Championship"), and its bell has to ring all the same (owner, 2026-12-31: "you can't alert
them because people might want to watch the world Jrs").
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QDialogButtonBox, QLabel

from streamselect.core import sports_catalog
from streamselect.core.games.described import names_no_game, unlisted_title
from streamselect.core.games.listing_text import league_matcher, norm
from streamselect.core.games.models import GameBroadcastDB
from streamselect.core.games.store import sport_settings
from streamselect.core.special_content import update_channel_special_content
from streamselect.data.games_alerts import due_league_notices, league_rule, waiting_leagues
from streamselect.data.layer import Data
from streamselect.gui.event_alert_notifier import EventAlertNotifier
from tests.conftest import inline_run_data
from tests.library_builder import seed
from tests.test_sports_view import _settle
from tests.test_watch_alerts_sports import _game

NOW = datetime(2026, 12, 31, 22, 50)
START = datetime(2026, 12, 31, 23, 0)
KEY = "hockey/World Juniors"
BELL = league_rule(KEY)
CANADA, RACE = "Canada vs. Czechia", "Stage 4: Pau to Lourdes"
OK = QDialogButtonBox.StandardButton.Ok


def _words(name):
    return league_matcher(next(lg for lg in sports_catalog.finder_leagues() if lg.name == name).words)


@pytest.fixture
def library(db):
    with seed(db) as lib:
        lib.source("p1")
        lib.channel("CA| TSN1 FHD", source="p1", media_type="live", id="tsn", category="CA| TSN")
        for cid, title in (("espn", CANADA), ("tour", RACE)):
            ch = lib.channel(f"US (ESPN+ 126) | {title} (2026-12-31 18:00:15)", source="p1", media_type="live", id=cid,
                             category="US| ESPN PLUS")
            update_channel_special_content(ch)
            ch.detected_title, ch.event_start_time = title, START
        for start in (START, START + timedelta(hours=2, minutes=30)):
            lib.session.add(GameBroadcastDB(
                sport="hockey", league="World Juniors", channel_id="tsn", title=unlisted_title("hockey", "World Juniors"),
                start_utc=start, stop_utc=start + timedelta(hours=2, minutes=30), from_guide=True, word_len=30, found_at=NOW))
    return db


@pytest.fixture
def make_view(library, qapp, owned_widgets):
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView

    def make(now=NOW):
        view = owned_widgets.own(SportsView(library, Config(), inline_run_data(library), clock=lambda: now))
        view.resize(1200, 1400)
        view.show()
        view.on_activate()
        _settle(qapp)
        return view
    return make


@pytest.mark.parametrize("title, league, game", [
    ("Live: 2027 IIHF World Junior Championship", "World Juniors", True),
    ("Live: Championnat mondial de hockey junior de l'IIHF 2027", "World Juniors", True),
    ("2027 IIHF World Junior Championship", "World Juniors", False),       # a repeat: not marked live
    ("Live: 2027 IIHF World Junior Pregame", "World Juniors", False),
    ("TSN World Juniors in 30", "World Juniors", False),
    ("Live: NFL", "NFL", True),
    ("NFL Live", "NFL", False),                                            # a show
])
def test_a_tournament_marked_live_is_a_game_nobody_names(title, league, game):
    assert names_no_game(norm(title), _words(league)) is game


def test_the_bell_rings_when_no_listing_names_the_teams(library):
    data, settings = Data(library), sport_settings()
    data.sports.set_alert(BELL, True)
    games, alerts, _h, _r, unlisted = data.sports.alert_check(list(settings), settings, lambda rules: [], NOW)
    assert games == [] and len(unlisted) == 2
    (notice,) = due_league_notices(games, alerts, NOW, 15, set(), settings, unlisted)
    assert (notice.title, notice.start_utc, notice.games) == ("Starting in 10 minutes", START, ())
    (line,) = data.sports.waiting_alerts(settings, NOW)[2]
    assert line.league_key == KEY and line.next_start == START

    shown, opened = [], []
    host = SimpleNamespace(config=SimpleNamespace(sport_settings_overrides={}, event_alert_lead_minutes=15, game_channel_prefs={}),
                           notification_manager=MagicMock(), show_sports_league=lambda *a: opened.append(a))
    host.notification_manager.show = lambda **kw: shown.append(kw)
    notifier = EventAlertNotifier(host, play=None, clock=lambda: NOW)
    for _ in range(2):
        notifier._on_data((games, alerts, {}, [], unlisted))
    (said,) = shown
    assert said["message"].startswith("World Juniors at ") and "don't name the teams" in said["message"]
    said["actions"][0][1]()
    assert opened == [("hockey", "World Juniors")]
    assert [i.title for i in notifier.upcoming] == [line.text]


def test_a_named_game_at_that_time_is_not_told_twice(library):
    data, settings = Data(library), sport_settings()
    data.sports.set_alert(BELL, True)
    _g, alerts, _h, _r, unlisted = data.sports.alert_check(list(settings), settings, lambda rules: [], NOW)
    from dataclasses import replace
    named = [replace(_game(1, START), league="World Juniors")]
    (notice,) = due_league_notices(named, alerts, NOW, 15, set(), settings, unlisted)
    assert list(notice.games) == named
    on_now = START + timedelta(minutes=5)
    (line,) = waiting_leagues(named, alerts, on_now, settings, unlisted)
    assert line.on_now == 1, "the unnamed listing at that time is that game"


@pytest.mark.parametrize("now", [NOW, START + timedelta(hours=3)])       # all to come; the last one on now
def test_a_tournament_without_a_named_game_has_its_section_and_bell(make_view, qapp, now):
    view = make_view(now)
    band = view.headers["hockey:league:World Juniors"]
    assert band.bell.isVisible() and band.bell.width() > 0
    band.bell.click()
    _settle(qapp)
    assert view._league_alerts == {KEY}


def _event(view, title):
    return next(e for e in view._events if e.title == title)


def test_a_typed_tournament_makes_a_game_with_a_bell_and_is_offered_again(library, make_view, owned_widgets, qapp):
    view = make_view()
    d = owned_widgets.own(view.what_game_dialog(_event(view, CANADA), []))
    d.sport.setCurrentIndex(d.sport.findData("hockey"))
    assert any(w.text() == "League or tournament" for w in d.findChildren(QLabel))
    d.league.setEditText("world juniors")
    assert d.answer(NOW).league == "World Juniors", "one that is listed is taken as listed"
    d.league.setEditText("a/b")
    assert not d.buttons.button(OK).isEnabled()
    d.league.setEditText("  Spengler   Cup ")
    assert "normal Spengler Cup game" in d.effect.text() and d.buttons.button(OK).isEnabled()
    assert [b.currentText() for b in d.teams] == ["Canada", "Czechia"], "the teams stay while a name is typed"
    answer = d.answer(NOW)
    Data(library).sports.save_answers([answer])
    view.reload()
    _settle(qapp)
    assert [(g.league, g.title) for g in view._raw] == [("Spengler Cup", "Canada vs Czechia")]
    assert view.headers["hockey:league:Spengler Cup"].bell.isVisible()
    settings = sport_settings()
    Data(library).sports.set_alert(league_rule("hockey/Spengler Cup"), True)
    games, alerts, _h, _r, unlisted = Data(library).sports.alert_check(list(settings), settings, lambda rules: [], NOW)
    (notice,) = due_league_notices(games, alerts, NOW, 15, set(), settings, unlisted)
    assert notice.league_key == "hockey/Spengler Cup"
    again = owned_widgets.own(view.what_game_dialog(_event(view, RACE), Data(library).sports.answers()))
    again.sport.setCurrentIndex(again.sport.findData("hockey"))
    assert again.league.findData("Spengler Cup") > 0


def test_a_race_keeps_its_tournament_without_teams(library, make_view, owned_widgets, qapp):
    view = make_view(START + timedelta(minutes=5))
    d = owned_widgets.own(view.what_game_dialog(_event(view, RACE), []))
    d.sport.setCurrentIndex(d.sport.findData("cycling"))
    d.league.setEditText("Tour of Oman")
    assert d.buttons.button(OK).isEnabled()
    Data(library).sports.save_answers([d.answer(NOW)])
    view.reload()
    _settle(qapp)
    event = next(e for e in view._events if e.answer_id)
    assert event.label == "Cycling · Tour of Oman"
    from streamselect.gui.broadcast_card import BroadcastCard
    card = next(c for c in view.findChildren(BroadcastCard) if c.isVisible() and c.item.title == event.title)
    assert "Cycling · Tour of Oman" in [w.text() for w in card.findChildren(QLabel) if w.isVisible()]


# ── one name for a league, wherever it is shown ──────────────────────────


@pytest.mark.parametrize("sport, league, beside, alone", [
    ("hockey", "NCAA (Women's)", "NCAA (Women's)", "NCAA (Women's) hockey"),
    ("basketball", "NCAAW", "NCAA (Women's)", "NCAA (Women's) basketball"),
    ("basketball", "NCAAB", "NCAA (Men's)", "NCAA (Men's) basketball"),
    ("american_football", "NCAAF", "NCAA", "NCAA football"),
    ("hockey", "NHL", "NHL", "NHL"),
    ("hockey", "World Juniors", "World Juniors", "World Juniors"),
    ("hockey", "Spengler Cup", "Spengler Cup", "Spengler Cup hockey"),               # typed
    ("hockey", "MN High School Hockey", "MN High School Hockey", "MN High School Hockey"),
])
def test_a_league_says_its_sport_only_where_it_must(sport, league, beside, alone):
    assert sports_catalog.league_label(sport, league) == beside
    assert sports_catalog.league_with_sport(sport, league) == alone
    assert league_rule(f"{sport}/{league}").label == alone


def test_college_hockey_is_named_by_its_own_words_only():
    def tag(name):
        t = sports_catalog.classify(name, "US| ESPN PLUS", True, event=True)
        return t.sport_type, t.league_name
    assert tag("NCAA Women's Hockey: Yale vs. Brown") == ("hockey", "NCAA (Women's)")
    assert tag("NCAA Men's Ice Hockey: Yale vs. Brown") == ("hockey", "NCAA (Men's)")
    assert tag("Hockey: Bemidji St vs. Boston College") == ("hockey", None)


def test_the_page_and_the_alert_show_the_name_and_keep_the_stored_one(library, make_view, owned_widgets, qapp):
    view = make_view()
    for sport, stored in (("hockey", "NCAA (Women's)"), ("basketball", "NCAAW")):
        d = owned_widgets.own(view.what_game_dialog(_event(view, CANADA), []))
        d.sport.setCurrentIndex(d.sport.findData(sport))
        d.league.setEditText("ncaa (women's)")
        assert d.answer(NOW).league == stored, "typed as shown, stored under its own name"
    Data(library).sports.save_answers([d.answer(NOW)])
    Data(library).sports.set_alert(league_rule("basketball/NCAAW"), True)
    view.reload()
    _settle(qapp)
    band = view.headers["basketball:league:NCAAW"]
    assert band.title.text() == "NCAA (Women's)" and band.title.isVisible() and band.bell.isVisible()
    assert view._league_alerts == {"basketball/NCAAW"}, "the alert set before is still its alert"
    assert not any(w.text() == "NCAAW" for w in view.findChildren(QLabel) if w.isVisible())
    settings = sport_settings()
    (line,) = Data(library).sports.waiting_alerts(settings, NOW)[2]
    assert line.text == "NCAA (Women's) basketball · 1 game today"


def test_the_name_a_league_had_is_still_found_and_taken(library, make_view, owned_widgets, qapp):
    """NCAAF, NCAAB and NCAAW name one sport's college league each (owner, 2027-01-01)."""
    view = make_view()
    for sport, old in (("american_football", "NCAAF"), ("basketball", "NCAAB"), ("basketball", "NCAAW")):
        d = owned_widgets.own(view.what_game_dialog(_event(view, CANADA), []))
        d.sport.setCurrentIndex(d.sport.findData(sport))
        d.league.setEditText(old.lower())
        assert d.league_name == old
        assert old not in [d.league.itemText(i) for i in range(d.league.count())]
    d.sport.setCurrentIndex(d.sport.findData("american_football"))
    d.league.setEditText("NCAA")
    Data(library).sports.save_answers([d.answer(NOW)])
    view.reload()
    _settle(qapp)
    assert view.headers["american_football:league:NCAAF"].title.text() == "NCAA"
    view._on_search("ncaaf")
    _settle(qapp)
    assert view.picker.rows["league", "american_football", "NCAAF"].spec.text == "NCAA"
