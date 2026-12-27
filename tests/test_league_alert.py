"""An alert for a whole league: one line, one notice per start time, no game marked by it."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtGui import QColor

from streamselect.core.games.store import sport_settings
from streamselect.data.games_alerts import (
    EITHER_SIDE, add_alert, by_scope, due_league_notices, due_notices, league_rule, rule_for, waiting_events,
    waiting_leagues,
)
from streamselect.data.layer import Data
from streamselect.gui import theme
from streamselect.gui.event_alert_notifier import EventAlertNotifier, alerted_items
from tests.conftest import destroy_widget
from tests.test_sports_view import LIVE_AT, _ink, _near, _settle, _view, games_db  # noqa: F401 (a fixture)
from tests.test_watch_alerts_sports import START, _game

SETTINGS = sport_settings()
NHL = league_rule("hockey/NHL")
AT_SIX = [_game(1, START), _game(2, START, "Dallas Stars", "Utah Mammoth"), _game(3, START + timedelta(hours=1), "A", "B")]


def test_games_that_start_together_are_one_notice_sent_once():
    before, sent = START - timedelta(minutes=15), set()
    (notice,) = due_league_notices(AT_SIX, [NHL], before, 15, sent, SETTINGS)
    assert notice.title == "Starting in 15 minutes" and len(notice.games) == 2
    sent.add(notice.key)
    assert due_league_notices(AT_SIX, [NHL], START, 15, sent, SETTINGS) == [], "not again at the start"
    assert due_league_notices(AT_SIX, [NHL], START, 0, set(), SETTINGS)[0].title == "Starting now"
    assert due_notices(AT_SIX, [NHL], before, 15, set(), SETTINGS) == [], "no notice for each game"


def test_a_team_you_also_follow_has_its_own_notice_and_line():
    wild = replace(rule_for(EITHER_SIDE, AT_SIX[0], "Minnesota Wild"), id="w")
    before = START - timedelta(minutes=15)
    (notice,) = due_league_notices(AT_SIX, [NHL, wild], before, 15, set(), SETTINGS)
    assert [g.team_a for g in notice.games] == ["Dallas Stars"]
    assert [g.team_a for _k, g, _t in due_notices(AT_SIX, [NHL, wild], before, 15, set(), SETTINGS)] == ["Minnesota Wild"]
    assert waiting_events(AT_SIX, [NHL, wild], before, SETTINGS, set()) == AT_SIX[:1]


def test_the_league_is_one_line_in_words():
    before = START - timedelta(minutes=30)
    (line,) = waiting_leagues(AT_SIX, [NHL], before, SETTINGS)
    assert line.text == "NHL · 3 games today" and line.next_start == START
    (line,) = waiting_leagues(AT_SIX[:2], [NHL], START + timedelta(minutes=5), SETTINGS)
    assert line.text == "NHL · 2 games on now" and line.next_start is None
    (line,) = waiting_leagues([_game(1, START + timedelta(days=3))], [NHL], START, SETTINGS)
    assert line.text == "NHL" and line.next_start == START + timedelta(days=3)
    assert waiting_leagues([replace(g, level=2) for g in AT_SIX], [NHL], before, SETTINGS) == [], "less certain games"
    (item,) = alerted_items(AT_SIX, [NHL], before, settings=SETTINGS)
    assert item.title == "NHL · 3 games today" and not item.live


def test_the_notice_names_the_games_and_opens_the_league():
    shown, opened = [], []
    config = SimpleNamespace(sport_settings_overrides={}, event_alert_lead_minutes=15, game_channel_prefs={})
    host = SimpleNamespace(config=config, notification_manager=MagicMock(),
                           show_sports_league=lambda *a: opened.append(a))
    host.notification_manager.show = lambda **kw: shown.append(kw)
    notifier = EventAlertNotifier(host, play=None, clock=lambda: START - timedelta(minutes=15))
    for _ in range(2):
        notifier._on_data((AT_SIX, [NHL], {}, []))
    (notice,) = shown
    assert notice["message"].startswith("2 NHL games at ") and "Dallas Stars vs Utah Mammoth" in notice["message"]
    notice["actions"][0][1]()
    assert opened == [("hockey", "NHL")]


def test_the_bell_lights_and_marks_no_game(games_db, qapp, owned_widgets):  # noqa: F811
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    band = view.headers["hockey:league:NHL"]
    off = band.bell.toolTip()
    band.bell.click()
    _settle(qapp)
    band = view.headers["hockey:league:NHL"]
    assert view._league_alerts == {"hockey/NHL"} and band.bell.toolTip() != off
    assert _near(_ink(band.bell), QColor(theme.COLOR_ACCENT))
    assert not any(c.bell.covering or c.property("alertOn") == "true" for c in view.cards)
    assert band.chip.geometry().right() < band.bell.geometry().left()
    assert "hockey:league:NHL" not in view._folded(), "the bell does not collapse the league"
    band.bell.click()
    _settle(qapp)
    assert view._league_alerts == set()


def test_going_to_a_league_waits_for_the_games_and_shows_an_unticked_one(games_db, qapp, owned_widgets):  # noqa: F811
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    view._set_hidden({"hockey/NHL"})
    _settle(qapp)
    assert "hockey:league:NHL" not in view.headers
    view._loaded = False
    view.go_to_league("hockey", "NHL")
    assert view._jumped is None
    view.reload()
    _settle(qapp)
    assert view._jumped == ("league", "hockey", "NHL") and "hockey:league:NHL" in view.headers


@pytest.fixture
def section(games_db, qapp, monkeypatch, tmp_path):  # noqa: F811
    from streamselect.core.config import Config
    from streamselect.gui.sidebar import alerts_sports
    from streamselect.gui.sidebar.alerts import WatchAlertsSection
    monkeypatch.setattr(alerts_sports, "now_utc", lambda: START - timedelta(minutes=30))
    with games_db.session_scope() as s:
        add_alert(s, NHL)
    made = WatchAlertsSection(Config(config_dir=tmp_path), games_db)
    made.resize(320, 500)
    made.show()
    yield made
    destroy_widget(made)


def test_watch_alerts_has_one_line_that_opens_sports_there(section, games_db, qapp):  # noqa: F811
    result = Data(games_db).sports.waiting_alerts(SETTINGS, START - timedelta(minutes=30))
    assert result[0] == [] and len(result[2]) == 1
    section._on_sports_ready(result)
    _settle(qapp)
    assert section._sports_list.count() == 1 and section.sports_waiting() == 1
    (row,) = section._league_rows
    assert row.time_lbl.isVisible() and "in 30 min" in row.time_lbl.text()
    opened = []
    section.leagueClicked.connect(lambda *a: opened.append(a))
    row.row_clicked.emit()
    assert opened == [("hockey", "NHL")]


def test_by_scope_keeps_the_league_rules_apart():
    wild = rule_for(EITHER_SIDE, AT_SIX[0], "Minnesota Wild")
    assert by_scope([NHL, wild]) == ([wild], {"hockey/NHL"}) and NHL.label == "NHL"


def test_the_window_opens_sports_at_the_league():
    from streamselect.gui.main_window_sports import _SportsViewMixin
    calls = []
    host = SimpleNamespace(
        sports_chip=SimpleNamespace(set_enabled=lambda on: calls.append(("lit", on))),
        _deactivate_view_chips=lambda keep: calls.append("others off"),
        switch_to_sports_view=lambda: calls.append("shown"),
        sports_view=SimpleNamespace(go_to_league=lambda *a: calls.append(a)))
    _SportsViewMixin.show_sports_league(host, "hockey", "NHL")
    assert calls == ["others off", ("lit", True), "shown", ("hockey", "NHL")]
