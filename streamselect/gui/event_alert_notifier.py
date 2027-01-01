"""Tell the user when an event they set an alert on is about to start, and when it starts.

Polls every 30 s (a cheap read of stored games and event rules, off the UI
thread through the host's ``_run_data``); the decision is
``core.games.alerts.due_notices`` and the lead time is
``Config.event_alert_lead_minutes`` (Sports Desk SV-Q43). Each notice offers
Play, which plays the channel the event's card would play.
"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from loguru import logger

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import fmt_time, now_utc
from streamselect.data.games_alerts import by_scope, due_league_notices, due_notices, expired_event_rules, waiting_leagues
from streamselect.core.games.auto_record import games_to_record
from streamselect.data.games_read import (ON_NOW, ENDING, arrange_feeds, best_feed, game_key, game_state)
from streamselect.core.games.store import sport_settings
from streamselect.core.tray_state import KIND_GAME, TrayItem
from streamselect.gui.tuned_timer import TunedTimer

#: Games a league's notice names; the rest are counted.
_NAMED = 5


class EventAlertNotifier(QObject):
    """Owns the poll; ``play`` is the host's play-by-channel-id slot."""

    #: Each poll's ``upcoming`` is in: the tray re-reads whether a game is live.
    updated = pyqtSignal()

    def __init__(self, host, play, parent=None, *, clock=now_utc):
        super().__init__(parent)
        self._host = host
        self._play = play
        self._clock = clock
        self._sent: set[str] = set()
        self._recorded: set[str] = set()           # games a record rule scheduled this run
        #: The alerted games from the latest poll, for the tray menu ("Tray Mode" TQ3).
        self.upcoming: list[TrayItem] = []
        self._timer = TunedTimer("sports_alerts_check", self)
        self._timer.timeout.connect(self.check)

    def start(self) -> None:
        """Poll every 30 s, and once as soon as the event loop runs: the games
        are already stored from the last session, and waiting a full interval
        kept the tray's live-game icon off for 20-30 s after launch (owner,
        2026-11-17)."""
        self._timer.start()
        QTimer.singleShot(0, self.check)

    def shutdown(self) -> None:
        self._timer.stop()

    def check(self) -> None:
        now = self._clock()
        settings = sport_settings(getattr(self._host.config, "sport_settings_overrides", None))
        sports = list(settings)

        def query(data):
            games, alerts, history, records, unlisted = data.sports.alert_check(
                sports, settings, lambda rules: expired_event_rules(rules, now, settings), now)
            manager = self._host.__dict__.get("recording_manager")
            due = (games_to_record(games, records, manager.history(), now, settings)
                   if records and manager is not None else [])
            return games, alerts, history, due, unlisted
        # A failed read or rule clean-up is logged; the next poll (30 s) tries again.
        self._host._run_data(query, self._on_data,
                             on_error=lambda exc: logger.warning("Event alerts: check failed: {}", exc))

    def _on_data(self, result) -> None:
        games, alerts, history, due, unlisted = (tuple(result) + ([], []))[:5] if result else ([], [], {}, [], [])
        config = self._host.config
        now = self._clock()
        settings = sport_settings(getattr(config, "sport_settings_overrides", None))

        def arranged(game):
            return arrange_feeds(game, config.game_channel_prefs.get(game.league_key, {}), history, now,
                                 settings.get(game.sport))
        self.upcoming = alerted_items(games, alerts, now, arranged, settings, unlisted)
        self.updated.emit()
        self._record(due, arranged, settings)
        if not alerts:
            return
        for key, game, title in due_notices(games, alerts, self._clock(),
                                            int(config.event_alert_lead_minutes), self._sent, settings):
            self._sent.add(key)
            game = arranged(game)
            feed = best_feed(game)
            logger.info("Event alert: {} — {} ({})", title, game.title, game.league)
            where = f" · plays on {feed.region + ' ' if feed.region else ''}{feed.station}" if feed else ""
            actions = [("Play", lambda cid=feed.channel_id: self._play(cid))] if feed else []
            self._host.notification_manager.show(
                title=title, message=f"{game.title} · {sports_catalog.league_with_sport(game.sport, game.league)}{where}",
                type="info", auto_dismiss_ms=60_000, actions=actions,
                alert="game", open_target="view:sports")
        for notice in due_league_notices(games, alerts, now, int(config.event_alert_lead_minutes), self._sent, settings,
                                         unlisted):
            self._sent.add(notice.key)
            sport, _, league = notice.league_key.partition("/")
            n, name = len(notice.games), sports_catalog.league_with_sport(sport, league)
            text = (f"{n} {name} game{'' if n == 1 else 's'} at {fmt_time(notice.start_utc)}" if n else
                    f"{name} at {fmt_time(notice.start_utc)}. The TV listings don't name the teams.")
            logger.info("League alert: {} — {}", notice.title, text)
            self._host.notification_manager.show(
                title=notice.title, message=text + "".join(f"\n{g.matchup}" for g in notice.games[:_NAMED])
                + (f"\nand {n - _NAMED} more" if n > _NAMED else ""),
                type="info", auto_dismiss_ms=60_000,
                actions=[("Show games", lambda s=sport, lg=league: self._host.show_sports_league(s, lg))],
                alert="game", open_target="view:sports")

    def _record(self, due, arranged, settings) -> None:
        """Schedule each game a record rule covers (``games_to_record``), on the channel
        "Record this game" would take, through the one schedule path (``auto``)."""
        from streamselect.gui.sports_game_record import record_choice, record_window

        config = self._host.config
        for game in due:
            key = game_key(game)
            if key in self._recorded:              # once per run, even before the row is read back
                continue
            self._recorded.add(key)
            game = arranged(game)
            feed = record_choice(game, config.game_channel_prefs.get(game.league_key, {}).get("preferred"))
            if feed is None:
                continue
            start, end = record_window(game, settings.get(game.sport))
            logger.info("Record rule: scheduling {} ({})", game.title, game.league)
            self._host.schedule_recording_from_programme(feed.channel_id, start, end, game.matchup, auto=True,
                                                         is_game=True)


def alerted_items(games, alerts, now, arranged=lambda g: g, settings=None, unlisted=()) -> list[TrayItem]:
    """The games an alert matches, as tray menu items; live ones marked LIVE. A league
    with an alert is one item.

    A live game carries the feed a click plays: the first of *arranged* (the
    user's preferred collection first, as on its card).
    """
    settings = settings if settings is not None else sport_settings()
    alerts = list(alerts)
    out = [TrayItem(w.next_start or now, w.text, "", "view:sports", live=bool(w.on_now), kind=KIND_GAME)
           for w in waiting_leagues(games, alerts, now, settings, unlisted)]
    alerts, _leagues = by_scope(alerts)
    for game in games:
        if not any(a.matches(game) for a in alerts):
            continue
        state = game_state(game, now, settings[game.sport]) if game.sport in settings else ""
        if state not in (ON_NOW, ENDING) and game.start_utc < now:
            continue                     # over, or past its usual length
        live = state in (ON_NOW, ENDING)
        feed = best_feed(arranged(game)) if live else None
        out.append(TrayItem(game.start_utc, game.matchup, sports_catalog.league_with_sport(game.sport, game.league), "view:sports",
                            live=live, channel_id=feed.channel_id if feed else None,
                            kind=KIND_GAME))
    return out
