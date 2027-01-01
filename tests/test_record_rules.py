"""Record rules (owner, 2026-12-01, AR1-AR10 defaults): record every game of a team, of
two teams meeting, or of a league; cancelling one game exempts it; a clash on an
automatic recording cancels it with a notice instead of asking."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

from streamselect.data.games_read import GameDTO, GameFeedDTO

NOW = datetime(2026, 12, 1, 12, 0)
HOCKEY = {"hockey": SimpleNamespace(usual_length=timedelta(minutes=165))}


def _game(a="Chicago Blackhawks", b="Minnesota Wild", hours=5, level=1, replay=False, league="NHL"):
    return GameDTO(id=1, sport="hockey", league=league, team_a=a, team_b=b,
                   start_utc=NOW + timedelta(hours=hours), level=level, replay=replay, collections=1,
                   feeds=(GameFeedDTO("ch1", "ch1", "c", False, "zone", "p1", "c"),))


def _rule(kind, game, side=""):
    from streamselect.data.games_alerts import rule_for
    from streamselect.core.watchlist_matching import RECORD
    from dataclasses import replace
    return replace(rule_for(kind, game, side), action=RECORD)


def test_each_rule_kind_picks_its_games():
    from streamselect.data.games_alerts import EITHER_SIDE, THESE_TWO, WHOLE_LEAGUE
    from streamselect.core.games.auto_record import games_to_record
    wild, other, nba = _game(), _game("Dallas Stars", "St. Louis Blues"), _game("Bulls", "Heat", league="NBA")
    games = [wild, other, nba]

    def picks(rule):
        return games_to_record(games, [rule], [], NOW, HOCKEY)
    assert picks(_rule(EITHER_SIDE, wild, "Minnesota Wild")) == [wild]
    assert picks(_rule(THESE_TWO, wild)) == [wild]
    assert picks(_rule(WHOLE_LEAGUE, wild)) == [wild, other], "every NHL game, not the NBA one"


def test_skips_replays_less_certain_far_off_and_already_recorded_or_cancelled():
    from streamselect.data.games_alerts import WHOLE_LEAGUE
    from streamselect.core.games.auto_record import games_to_record
    g = _game()
    rule = _rule(WHOLE_LEAGUE, g)
    for skipped in (_game(replay=True), _game(level=2), _game(hours=60), _game(hours=-4)):
        assert games_to_record([skipped], [rule], [], NOW, HOCKEY) == []
    for state in ("scheduled", "cancelled", "completed"):
        row = SimpleNamespace(channel_id="ch1", state=state, starts_at=g.start_utc - timedelta(minutes=2),
                              ends_at=g.start_utc + timedelta(hours=3))
        assert games_to_record([g], [rule], [row], NOW, HOCKEY) == [], f"{state}: never re-created"


def test_alert_rules_and_record_rules_are_kept_apart(tmp_path):
    from streamselect.core.database import Database
    from streamselect.data.games_alerts import EITHER_SIDE, add_alert, load_alerts, rule_for
    from streamselect.core.watchlist_matching import RECORD
    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.create_tables()
    rule = rule_for(EITHER_SIDE, _game(), "Minnesota Wild")
    with db.session_scope() as s:
        add_alert(s, rule)
        add_alert(s, rule, RECORD)            # same rule, other switch: a second row
    with db.session_scope() as s:
        assert [a.action for a in load_alerts(s)] == ["notify"]
        assert [a.action for a in load_alerts(s, RECORD)] == ["record"]


def test_a_rule_schedules_on_the_card_channel_once(qapp):
    from streamselect.gui.event_alert_notifier import EventAlertNotifier
    host = SimpleNamespace(config=SimpleNamespace(game_channel_prefs={}), schedule_recording_from_programme=MagicMock())
    n = EventAlertNotifier(host, play=lambda cid: None)
    g = _game()
    n._record([g, g], lambda x: x, HOCKEY)
    host.schedule_recording_from_programme.assert_called_once()
    args, kw = host.schedule_recording_from_programme.call_args
    assert args[0] == "ch1" and args[1] == g.start_utc and kw == {"auto": True, "is_game": True}


def test_an_automatic_clash_cancels_with_a_notice_never_a_dialog():
    from streamselect.gui.main_window_downloads import _DownloadsMixin
    host = SimpleNamespace(recording_manager=MagicMock(), notification_manager=MagicMock(),
                           _resolve_recording_conflict=MagicMock(),
                           config=SimpleNamespace(recording_clash_prefer_games=False))
    host.recording_manager.schedule.return_value = SimpleNamespace(
        scheduled=True, recording_id="new", conflicts=[("old", "Other game")],
        game_conflicts=frozenset())
    ch = SimpleNamespace(id="ch1", provider_id="p1", name="C", stream_url="u")
    _DownloadsMixin._schedule_and_announce(host, ch, NOW, NOW + timedelta(hours=3), "Wild", pad=True, auto=True)
    host.recording_manager.cancel.assert_called_once_with("new")
    host._resolve_recording_conflict.assert_not_called()
    assert "clashes" in host.notification_manager.show.call_args.kwargs["title"]


def test_the_game_menu_offers_rules_and_dont_record(qapp, owned_widgets):
    from PyQt6.QtCore import pyqtSignal
    from PyQt6.QtWidgets import QMenu, QWidget
    from streamselect.gui.sports_view_recordings import SportsRecordingsMixin

    class _View(SportsRecordingsMixin, QWidget):
        recordingCancelRequested = pyqtSignal(str)
        recordGameRequested = pyqtSignal(str, object, object, str)
        sports = HOCKEY

        def _prefs(self, _k):
            return {}

    v = owned_widgets.own(_View())
    g = _game()
    v._record_rules = [_rule("league", g)]
    v._recordings = (SimpleNamespace(recording_id="r1", channel_id="ch1", state="scheduled",
                                     starts_at=g.start_utc, ends_at=g.start_utc + timedelta(hours=3)),)
    menu = owned_widgets.own(QMenu())
    v._add_record_actions(menu, g)
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert "Don't record this game" in acts and not any(t.startswith("Record this game") for t in acts)
    assert acts["Record every NHL game"].isChecked() and not acts["Record every Minnesota Wild hockey game"].isChecked()
    got = []
    v.recordingCancelRequested.connect(got.append)
    acts["Don't record this game"].trigger()
    assert got == ["r1"]


def _texts(menu):
    return [a.text() for a in menu.actions() if a.text()]


def test_one_game_menu_bell_card_and_row_are_mirrored(qapp, owned_widgets, monkeypatch):
    """The bell's menu, the card's right-click and a row's right-click show the same alert
    and record items (owner, 2026-12-01)."""
    from PyQt6.QtWidgets import QMenu
    from streamselect.data.games_read import ON_NOW, UPCOMING
    from streamselect.gui.game_card import GameCard

    g = _game()
    up = owned_widgets.own(GameCard(g, UPCOMING, NOW, timedelta(minutes=165)))
    up.bell.extend_menu = lambda m: m.addAction("Record every NHL game")
    bell = _texts(up.bell.build_menu())
    assert "Alert me for this event" in bell and bell[-1] == "Record every NHL game"
    assert _texts(up.build_context_menu()) == bell, "an upcoming card's right-click is the bell's menu"
    live = owned_widgets.own(GameCard(g, ON_NOW, g.start_utc + timedelta(minutes=30), timedelta(minutes=165)))
    live.bell.extend_menu = lambda m: m.addAction("Record every NHL game")
    texts = _texts(live.build_context_menu())
    assert texts[0] == "Mark as finished" and texts[-len(_texts(live.bell.build_menu())):] == _texts(
        live.bell.build_menu()), "on now: its own items, then the same bell menu"

    from PyQt6.QtCore import QPoint
    from streamselect.gui.sports_view_menus import SportsMenusMixin

    class _Host(SportsMenusMixin, QMenu):
        channelMenuRequested = SimpleNamespace(emit=lambda *_a: None)
        sports = {g.sport: None}

        def _add_not_finished(self, menu, game):
            menu.addAction("Not finished — still on")

    host = owned_widgets.own(_Host())
    monkeypatch.setattr("streamselect.gui.sports_view_menus.game_state", lambda *_a: UPCOMING)
    host._clock = lambda: NOW
    host._game_menu(g, QPoint(), up.bell, still_on=True)
    menu = owned_widgets.own(QMenu())
    host.menu_lead(g.playable[0].channel_id)(menu)
    assert _texts(menu) == ["Not finished — still on", *bell, "What game is this?…", "Why is this here?…"]


def test_the_record_tag_opens_the_game_menu(qapp, owned_widgets):
    from PyQt6.QtCore import QPoint, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from streamselect.gui.sports_view_recordings import _MenuTag

    opened = []
    bell = SimpleNamespace(build_menu=lambda: SimpleNamespace(exec=lambda at: opened.append(at)))
    tag = owned_widgets.own(_MenuTag("RECORD ON", bell))
    ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(2, 2), QPointF(2, 2),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    tag.mousePressEvent(ev)
    assert len(opened) == 1 and isinstance(opened[0], QPoint)
    assert tag.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_a_finished_game_offers_only_the_rules(qapp, owned_widgets):
    from PyQt6.QtWidgets import QMenu, QWidget
    from streamselect.gui.sports_view_recordings import SportsRecordingsMixin

    class _View(SportsRecordingsMixin, QWidget):
        sports = HOCKEY

        def _prefs(self, _k):
            return {}

    v = owned_widgets.own(_View())
    menu = owned_widgets.own(QMenu())
    v._add_record_actions(menu, _game(), finished=True)
    texts = _texts(menu)
    assert texts and all(t.startswith(("Record every", "Record whenever")) for t in texts)
