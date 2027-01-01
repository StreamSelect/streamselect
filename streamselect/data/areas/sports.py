"""Sports: the stored games, their alerts and watch history, as the views ask for them.

Scenario methods (owner, 2026-12-10: complex helpers combine the small ones): the
Sports view's read and the alert check each answer in ONE session, built from the
games store functions, which stay the small pieces.
"""

from __future__ import annotations

from datetime import datetime

from streamselect.data.event_answers import FINISHED, RECENT, EventAnswer, load_answers, remove_answers, save_answer
from streamselect.data.games_alerts import add_alert, by_scope, load_alerts, remove_alerts
from streamselect.data.games_broadcasts import load_broadcasts, load_unlisted
from streamselect.data.games_identify import confirmed_teams
from streamselect.data.games_read import load_games, load_watch_history, mark_finished, mark_not_finished
from streamselect.core import app_tuning
from streamselect.core.event_datetime import event_duration
from streamselect.core.repositories.provider import ProviderRepository
from streamselect.core.watchlist_matching import NOTIFY, RECORD
from streamselect.data.games_store import load_league_watch
from streamselect.data.other_events import load_alert_events, load_other_events


class SportsArea:
    def __init__(self, db) -> None:
        self._db = db

    def view_snapshot(self, sports, top: int, now: datetime) -> tuple:
        """Everything the Sports view renders: ``(games, watch history, alert rules,
        league watch, other broadcasts, record rules, known teams per league, events no
        league claimed, games to come that nothing names, replays)``."""
        with self._db.session_scope(commit=False) as session:
            hidden = set(ProviderRepository(session).get_hidden_provider_ids())
            games = [g for sp in sports for g in load_games(session, sp, hidden, 1, top)]
            over, within = load_answers(session, FINISHED, RECENT), app_tuning.span("events_same_start")
            broadcasts = [b for b in load_broadcasts(session, sports, hidden, now)
                          if not any(a.fits(b.title, b.start_utc, within) for a in over)]
            return (games, load_watch_history(session, sports), load_alerts(session),
                    load_league_watch(session), broadcasts,
                    load_alerts(session, RECORD), confirmed_teams(session),
                    load_other_events(session, hidden, now, length=event_duration(),
                                      ahead=app_tuning.span("events_ahead"),
                                      same_start=within),
                    load_unlisted(session, sports, hidden, now),
                    [g for sp in sports for g in load_games(session, sp, hidden, 3, 3) if g.replay])

    def waiting_alerts(self, settings, now: datetime) -> tuple:
        """Watch Alerts' Sports group: ``(alerted events still to come or on now, on
        shown sources; their watch history; the leagues with an alert)``."""
        from streamselect.data.games_alerts import waiting_events, waiting_leagues, watched_game_ids

        with self._db.session_scope(commit=False) as session:
            alerts = load_alerts(session)
            if not alerts:
                return [], {}, []
            hidden = set(ProviderRepository(session).get_hidden_provider_ids())
            games = [g for sp in settings for g in load_games(session, sp, hidden, 1, 2)]
            games += self._alert_events(session, hidden, now, alerts, games)
            waiting = waiting_events(games, alerts, now, settings,
                                     watched_game_ids(session, games, settings))
            return (waiting, load_watch_history(session, settings) if waiting else {},
                    waiting_leagues(games, alerts, now, settings,
                                    load_unlisted(session, settings, hidden, now, on_now=True) if by_scope(alerts)[1] else ()))

    def alert_check(self, sports, settings, expired, now: datetime) -> tuple:
        """The event-alert poll: ``(games, alert rules, watch history, record rules, the
        games nothing names of the sports, when a league has an alert)``.

        One-event rules whose event is over are deleted first (*expired* picks them
        from the loaded rules); games are read only when a rule exists."""
        with self._db.session_scope() as session:
            alerts = load_alerts(session)
            gone = expired(alerts)
            if gone:
                remove_alerts(session, gone)
                alerts = [a for a in alerts if a.id not in gone]
            records = load_alerts(session, RECORD)
            if not alerts and not records:
                return [], [], {}, [], []
            hidden = set(ProviderRepository(session).get_hidden_provider_ids())
            games = [g for sp in sports for g in load_games(session, sp, hidden, 1, 2)]
            games += self._alert_events(session, hidden, now, alerts, games)
            return (games, alerts, load_watch_history(session, settings), records,
                    load_unlisted(session, settings, hidden, now, on_now=True) if by_scope(alerts)[1] else [])

    @staticmethod
    def _alert_events(session, hidden: set[str], now: datetime, alerts, games) -> list:
        return load_alert_events(session, hidden, now, alerts, games, length=event_duration(),
                                 ahead=app_tuning.span("events_ahead"), same_start=app_tuning.span("events_same_start"))

    def set_alert(self, rule, on: bool, action: str = NOTIFY, instead_of=()) -> None:
        """Add one event rule, or remove every rule of *action* matching it. Those of
        *instead_of* (ids) go either way."""
        with self._db.session_scope() as session:
            remove_alerts(session, instead_of)
            if on:
                add_alert(session, rule, action)
            else:
                remove_alerts(session, [a.id for a in load_alerts(session, action)
                                        if a.like(rule) and a.scope == rule.scope])

    def answers(self) -> list[EventAnswer]:
        """Everything the user said about events and games, the latest given first."""
        with self._db.session_scope(commit=False) as session:
            return sorted(load_answers(session), key=lambda a: (a.answered_at, a.id), reverse=True)

    def save_answers(self, answers: list[EventAnswer]) -> None:
        with self._db.session_scope() as session:
            for answer in answers:
                save_answer(session, answer)

    def remove_answers(self, ids: list[int]) -> None:
        with self._db.session_scope() as session:
            remove_answers(session, ids)

    def mark_not_finished(self, game, now: datetime, settings) -> None:
        with self._db.session_scope() as session:
            mark_not_finished(session, game, now, settings)

    def mark_finished(self, game, ended: datetime) -> None:
        with self._db.session_scope() as session:
            mark_finished(session, game, ended)
