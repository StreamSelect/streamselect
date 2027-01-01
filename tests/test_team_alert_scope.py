"""What a team alert covers: its sport, its league, or any sport (owner, 2026-12-31: "most
people by default want to only see the team play in the Sport/League they're interested in"),
and the events that name a team and nothing else, which it must not miss.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QMenu

from streamselect.core.games.auto_record import games_to_record
from streamselect.core.games.store import sport_settings
from streamselect.core.special_content import update_channel_special_content
from streamselect.core.watchlist_matching import RECORD
from streamselect.data.event_answers import SET, EventAnswer
from streamselect.data.event_placing import event_key
from streamselect.data.games_alerts import (
    EITHER_SIDE, THESE_TWO, THIS_EVENT, add_alert, load_alerts, rule_for, scopes_for,
)
from streamselect.data.games_read import GameDTO
from streamselect.data.layer import Data
from streamselect.gui import theme
from streamselect.gui.alert_menu import add_alert_actions
from streamselect.gui.event_alert_notifier import EventAlertNotifier
from tests.conftest import inline_run_data
from tests.library_builder import seed
from tests.test_sports_view import _settle

NOW = datetime(2026, 12, 31, 23, 40)
START = datetime(2026, 12, 31, 23, 30)
SOON = NOW + timedelta(minutes=10)
MORE = "More team alerts"
WOMEN, MEN = "NCAA (Women's)", "NCAA (Men's)"
SETTINGS = sport_settings()


def _game(sport="hockey", league=WOMEN, a="Bemidji State", b="Boston College", start=START, level=1, gid=1):
    return GameDTO(gid, sport, league, a, b, start, level, False, 1, ())


TEAM = rule_for(EITHER_SIDE, _game(), "Bemidji State")


@pytest.fixture
def library(db):
    with seed(db) as lib:
        lib.source("p1")
        for cid, name, title, start in (
                ("none", "US (ESPN+ 140) | Bemidji St vs. #14 Boston College", "Bemidji St vs. #14 Boston College", START),
                ("hockey", "US (ESPN+ 241) | Hockey: Bemidji St vs. Brown", "Hockey: Bemidji St vs. Brown", SOON),
                ("ball", "US (ESPN+ 300) | Baseball: Bemidji State vs. Yale", "Baseball: Bemidji State vs. Yale", SOON),
                ("other", "US (ESPN+ 301) | Ohio State vs. Yale", "Ohio State vs. Yale", SOON)):
            name = f"{name} ({start:%Y-%m-%d %H:%M:%S})"
            ch = lib.channel(name, source="p1", media_type="live", id=cid, category="US| ESPN PLUS")
            update_channel_special_content(ch)
            ch.detected_title, ch.event_start_time = title, start
    return db


@pytest.mark.parametrize("sport, league, covered", [
    ("hockey", WOMEN, True), ("hockey", "", True), ("", "", True),
    ("hockey", MEN, False), ("baseball", "", False), ("basketball", "NCAAW", False)])
def test_a_schools_alert_leaves_out_only_what_is_known_to_be_another(sport, league, covered):
    assert TEAM.scope == f"hockey/{WOMEN}"
    assert TEAM.matches(_game(sport, league)) is covered
    assert rule_for(EITHER_SIDE, _game(), "Bemidji State", "").matches(_game(sport, league)), "any sport"
    assert rule_for(EITHER_SIDE, _game(), "Bemidji State", "hockey").matches(_game(sport, league)) is (sport in ("hockey", ""))


def test_a_clubs_alert_is_for_its_sport_in_any_league():
    assert scopes_for("hockey", "NHL") == ["hockey", "hockey/NHL", ""]
    assert scopes_for("hockey", "") == ["hockey", ""] and scopes_for("", "") == [""]
    pair = rule_for(THESE_TWO, _game("hockey", "NHL", "Boston Bruins", "Dallas Stars"))
    assert pair.scope == "hockey" and pair.matches(_game("hockey", "", "Boston Bruins", "Dallas Stars"))
    assert not pair.matches(_game("hockey", "NHL", "Boston Bruins", "Utah Mammoth"))


def test_the_scope_is_stored_and_an_alert_from_before_covers_any_sport(library):
    from streamselect.core.database import AlertPatternDB
    with library.session_scope() as s:
        add_alert(s, TEAM)
        add_alert(s, rule_for(EITHER_SIDE, _game("american_football", "NCAAF"), "Bemidji State"))
        s.add(AlertPatternDB(id="old", name="x", pattern_type="event", pattern_value="Minnesota Wild", match_mode="any",
                             description="", applies_to="events", action="notify"))
    with library.session_scope(commit=False) as s:
        scopes = {a.id: a.scope for a in load_alerts(s)}
    assert sorted(scopes.values()) == ["", "american_football/NCAAF", f"hockey/{WOMEN}"], "one school, two sports, two alerts"
    assert scopes["old"] == ""


def test_events_naming_the_team_ring_and_say_what_is_not_known(library):
    data = Data(library)
    data.sports.set_alert(TEAM, True)
    games, alerts, _h, _r, _u = data.sports.alert_check(list(SETTINGS), SETTINGS, lambda rules: [], NOW)
    assert {(g.sport, g.team_a, g.team_b) for g in games} == {
        ("", "Bemidji St", "Boston College"), ("hockey", "Bemidji St", "Brown")}, "not the baseball, nor another State"
    assert len({g.id for g in games}) == 2
    shown = []
    host = SimpleNamespace(config=SimpleNamespace(sport_settings_overrides={}, event_alert_lead_minutes=15, game_channel_prefs={}),
                           notification_manager=MagicMock())
    host.notification_manager.show = lambda **kw: shown.append(kw)
    notifier = EventAlertNotifier(host, play=None, clock=lambda: NOW)
    notifier._on_data((games, alerts, {}, [], []))
    said = {n["title"]: n["message"] for n in shown}
    assert set(said) == {"Starting now", "Starting in 10 minutes"} and len(shown) == 2
    assert "Boston College · sport not listed" in said["Starting now"]
    assert "Brown · hockey, league not known" in said["Starting in 10 minutes"]
    waiting = data.sports.waiting_alerts(SETTINGS, NOW)[0]
    assert {g.team_b for g in waiting} == {"Boston College", "Brown"}
    assert [(i.live, i.channel_id) for i in notifier.upcoming] == [(True, "none"), (False, None)]


def test_nothing_is_recorded_on_a_guess(library):
    data = Data(library)
    data.sports.set_alert(TEAM, True)
    data.sports.set_alert(TEAM, True, RECORD)
    games, _a, _h, records, _u = data.sports.alert_check(list(SETTINGS), SETTINGS, lambda rules: [], NOW)
    assert games and records and games_to_record(games, records, [], NOW, SETTINGS) == []
    sure = _game(start=SOON)
    assert games_to_record([sure, _game("baseball", "", start=SOON)], records, [], NOW, SETTINGS) == [sure]


def test_an_event_the_user_made_a_game_is_told_once(library):
    data = Data(library)
    data.sports.set_alert(TEAM, True)
    title = "Bemidji St vs. #14 Boston College"
    data.sports.save_answers([EventAnswer(SET, title, START, NOW, key=event_key(title), sport="hockey", league=WOMEN,
                                          team_a="Bemidji State", team_b="Boston College")])
    games = data.sports.alert_check(list(SETTINGS), SETTINGS, lambda rules: [], NOW)[0]
    assert [g.league for g in games if g.start_utc == START] == [WOMEN]


def test_an_alert_for_one_event_holds_once_its_league_is_known():
    rule = rule_for(THIS_EVENT, _game("", "", "Bemidji St"))
    assert rule.matches(_game()) and not rule.matches(_game(start=SOON))
    assert not rule.matches(_game(b="Brown"))


def _items(menu):
    return [(a.text(), a.isChecked()) for a in menu.actions() if a.text()]


def test_the_menu_shows_the_usual_choice_and_offers_the_others(owned_widgets):
    chosen = []
    menu = owned_widgets.own(QMenu())
    add_alert_actions(menu, _game(), [], lambda *a: chosen.append(a))
    assert _items(menu) == [("Alert me for this event", False), (f"Alert me for every Bemidji State {WOMEN} hockey event", False),
                            (f"Alert me for every Boston College {WOMEN} hockey event", False),
                            (f"Alert me whenever Bemidji State meet Boston College in {WOMEN} hockey", False), (MORE, False)]
    more = next(a for a in menu.actions() if a.text() == MORE).menu()
    assert _items(more)[:2] == [("Alert me for every Bemidji State hockey event", False),
                                ("Alert me for every Bemidji State event, in any sport", False)]
    more.actions()[1].trigger()
    assert chosen == [(EITHER_SIDE, "Bemidji State", True, "")]
    wide = owned_widgets.own(QMenu())
    add_alert_actions(wide, _game(), [rule_for(EITHER_SIDE, _game(), "Bemidji State", "")], lambda *a: None)
    assert ("Alert me for every Bemidji State event, in any sport", True) in _items(wide), "the alert set is what is shown"


def test_an_event_cards_alert_is_set_changed_and_outlined(library, qapp, owned_widgets):
    from streamselect.core.config import Config
    from streamselect.gui.broadcast_card import BroadcastCard
    from streamselect.gui.sports_view import SportsView
    view = owned_widgets.own(SportsView(library, Config(), inline_run_data(library), clock=lambda: NOW))
    view.resize(1200, 1400)
    view.show()
    view.on_activate()
    _settle(qapp)

    def card():
        return next(c for c in view.findChildren(BroadcastCard) if c.isVisible() and "Bemidji" in c.item.title)

    def menu():
        c = card()
        view._event_menu(c.item, c.item.channels[0].channel_id, c.mapToGlobal(c.rect().center()))
        made = owned_widgets.own(QMenu())
        view.menu_lead(c.item.channels[0].channel_id)(made)
        return made

    def edge():
        c = card()
        return QColor(c.grab().toImage().pixel(c.width() // 2, 0))
    before = edge()
    any_sport = "Alert me for every Bemidji St event, in any sport"
    next(a for a in menu().actions() if a.text() == any_sport).trigger()
    _settle(qapp)
    assert [(a.sides, a.scope) for a in view._alerts] == [(("Bemidji St",), "")]
    ok = QColor(theme.COLOR_OK)
    assert edge() != before and abs(edge().hue() - ok.hue()) < 12, "outlined in green, like a game's card"
    view._set_alert(_game(), EITHER_SIDE, "Bemidji St", True, "hockey")
    _settle(qapp)
    assert [a.scope for a in view._alerts] == ["hockey"], "the new choice takes the old one's place"
    shown = next(a for a in menu().actions() if a.text() == "Alert me for every Bemidji St hockey event")
    assert shown.isChecked()
    shown.trigger()
    _settle(qapp)
    assert view._alerts == []


def test_a_nickname_is_filled_in_next_time_for_that_team_and_league(library, qapp, owned_widgets):
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView
    view = owned_widgets.own(SportsView(library, Config(), inline_run_data(library), clock=lambda: NOW))
    view.on_activate()
    _settle(qapp)
    before = EventAnswer(SET, "x", START, NOW, sport="hockey", league=WOMEN, team_a="Bemidji St", team_b="Yale", also_a="Beavers")
    event = next(e for e in view._events if "Brown" in e.title)
    d = owned_widgets.own(view.what_game_dialog(event, [before]))
    assert [b.text() for b in d.also] == ["", ""]
    d.league.setCurrentIndex(d.league.findData(WOMEN))
    assert [b.text() for b in d.also] == ["Beavers", ""]
    d.league.setCurrentIndex(d.league.findData(MEN))
    assert d.also[0].text() == "", "the men's team was given none"
    d.also[0].setText("Mine")
    d.league.setCurrentIndex(d.league.findData(WOMEN))
    assert d.also[0].text() == "Mine", "what is typed stays"
