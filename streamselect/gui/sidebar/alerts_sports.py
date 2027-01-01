"""The Watch Alerts "Sports" group: events you set an alert on, upcoming or live.

One row per event (two games between the same teams on back-to-back days are
two rows), drawn with the EPG group's own row (``_AlertRow``), so a live event
shows the same progress bar and an upcoming one the same time to its start. No
``+1`` pill: the bar or the time is what a row says (owner, 2026-11-13).

An event leaves by itself — when it is over, marked finished, or watched — and
the rule that matched it stays (``core.games.alerts.waiting_events``). Sits
directly under EPG because both are time-bound (owner).

A mixin like the section's other groups: it holds no state of its own beyond the
widgets ``_build_sports_group`` makes, reached through ``self``.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QListWidgetItem, QWidget
from loguru import logger

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import is_local_today, now_utc, to_local
from streamselect.data.games_alerts import _BASE
from streamselect.data.games_read import (
    UPCOMING, GameDTO, arrange_feeds, best_feed, game_state,
)
from streamselect.core.games.store import sport_settings
from streamselect.data.layer import Data
from streamselect.gui.relative_time import humanize_remaining, humanize_until
from streamselect.gui.sidebar.alerts_rows import _AlertRow
from streamselect.gui.sidebar.base import GroupHeading
from streamselect.gui.sports_game_record import record_window
from streamselect.gui.tuned_timer import TunedTimer

#: How often the group re-reads its events: a start, an end or a watch changes membership.


def _live_end(game: GameDTO, now, settings):
    """The end a live row's bar counts down to: the sport's usual length, then its long limit."""
    end = game.start_utc + settings.usual_length
    return end if now < end else game.start_utc + settings.long_limit


class SportsGroupMixin:
    """Builds, loads and draws the Sports group; wired from ``WatchAlertsSection``."""

    def _build_sports_group(self) -> None:
        """The heading and list, added to the section's content layout (called from
        ``create_content`` right after the EPG group)."""
        self._sports_collapsed = False
        self._sports_games: list[GameDTO] = []
        self._sports_leagues: list = []           # data.games_alerts.LeagueWaiting
        self._sports_rows: list[tuple[_AlertRow, GameDTO]] = []
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 1)
        row.setSpacing(4)
        self._sports_toggle = GroupHeading(
            "Sports", interactive=True,
            tooltip=("Events you set an alert on with the Sports bell, upcoming or live. "
                     "Each one goes by itself once it is over or you start watching it. "
                     "Click to collapse or expand"),
        )
        self._sports_toggle.clicked.connect(self._toggle_sports_group)
        row.addWidget(self._sports_toggle)
        row.addStretch()
        self._sports_hdr_container = QWidget()
        self._sports_hdr_container.setLayout(row)
        self._sports_hdr_container.hide()
        self.content_layout.addWidget(self._sports_hdr_container)

        self._sports_list = self._make_group_list()
        self._sports_list.itemDoubleClicked.connect(self._on_sports_double_clicked)
        self._sports_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._sports_list.customContextMenuRequested.connect(self._on_sports_context_menu)
        self.content_layout.addWidget(self._sports_list)

        self._sports_timer = TunedTimer("sports_list_reread", self)
        self._sports_timer.timeout.connect(self.refresh_sports)
        self._sports_timer.start()
        QTimer.singleShot(0, self.refresh_sports)

    # ── data ─────────────────────────────────────────────────────────────
    def refresh_sports(self) -> None:
        """Re-read the alerted events off the UI thread (the section's own executor)."""
        executor = self.__dict__.get("_executor")
        if executor is None or self.db is None:
            return
        settings = sport_settings(getattr(self.config, "sport_settings_overrides", None))

        def work():
            try:
                return Data(self.db).sports.waiting_alerts(settings, now_utc())
            except Exception as exc:  # noqa: BLE001 — any failure: keep the last rows
                logger.warning("Watch Alerts Sports: could not read alerted events: {}", exc)
                return None
        try:
            future = executor.submit(work)
        except RuntimeError:        # the section is shutting down
            return
        future.add_done_callback(lambda f: self._sports_ready.emit(f.result()))

    def _on_sports_ready(self, result) -> None:
        if result is None:
            return
        games, history, self._sports_leagues = result
        now = now_utc()
        prefs = getattr(self.config, "game_channel_prefs", {}) or {}
        settings = sport_settings(getattr(self.config, "sport_settings_overrides", None))
        self._sports_games = [arrange_feeds(g, prefs.get(g.league_key, {}), history, now, settings.get(g.sport))
                              for g in games]
        self._render_sports()

    # ── drawing ──────────────────────────────────────────────────────────
    def _render_sports(self) -> None:
        games, n = self._sports_games, self.sports_waiting()
        self._sports_list.clear()
        self._sports_rows, self._league_rows = [], []
        self._sports_toggle.set_count(n or None)
        self._sports_toggle.set_news(n if self._sports_collapsed else 0)
        self._sports_hdr_container.setVisible(bool(n))
        self._sports_list.setVisible(bool(n) and not self._sports_collapsed)
        if n and not self._sports_collapsed:
            settings = sport_settings(getattr(self.config, "sport_settings_overrides", None))
            now = now_utc()
            for g in games:
                self._add_sports_row(g, settings.get(g.sport, _BASE), now)
            for league in self._sports_leagues:
                self._add_league_row(league, now)
            QTimer.singleShot(0, self.reapply_row_budget)
        self._recompute_empty()
        self.refresh_header_status()

    def _add_sports_row(self, game: GameDTO, settings, now) -> None:
        live = game_state(game, now, settings) != UPCOMING
        feed = best_feed(game)
        if live:
            when = _live_end(game, now, settings)
            text = humanize_remaining(when, now)
        else:
            when = game.start_utc
            text = humanize_until(when, now, to_local=to_local, is_local_today=is_local_today)
        row = _AlertRow(game.title, text, self.config, when=when, live=live,
                        started_at=game.start_utc if live else None,
                        region=feed.region if feed else "",
                        bar_source=feed.station if feed else "", marker_column=False)
        cid = feed.channel_id if feed else ""
        row.play_clicked.connect(lambda c=cid: c and self.alertClicked.emit(c))
        row.row_clicked.connect(lambda c=cid: c and self.channel_selected.emit(c))
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, cid)
        where = f"\nPlays on {feed.region + ' ' if feed.region else ''}{feed.station}" if feed else ""
        item.setToolTip(f"{game.title} · {sports_catalog.place_words(game.sport, game.league)}{where}\nDouble-click to play")
        self._sports_list.addItem(item)
        item.setSizeHint(row.sizeHint())
        self._sports_list.setItemWidget(item, row)
        self._sports_rows.append((row, game))

    def _add_league_row(self, league, now) -> None:
        """A league with an alert: one line, after the games, opening Sports there (SX-Q6)."""
        start = league.next_start
        row = _AlertRow(league.text, humanize_until(start, now, to_local=to_local, is_local_today=is_local_today),
                        self.config, when=start, live=False, marker_column=False)
        row.time_lbl.setVisible(start is not None)
        sport, _, name = league.league_key.partition("/")
        row.row_clicked.connect(lambda: self.leagueClicked.emit(sport, name))
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, "")
        item.setToolTip(f"Every {sports_catalog.league_with_sport(sport, name)} game" + (", and when the next one starts" if start else "")
                        + "\nClick to open Sports there")
        self._sports_list.addItem(item)
        item.setSizeHint(row.sizeHint())
        self._sports_list.setItemWidget(item, row)
        self._league_rows.append(row)

    def _toggle_sports_group(self) -> None:
        self._sports_collapsed = not self._sports_collapsed
        self._save_folds()
        self._render_sports()

    def _on_sports_double_clicked(self, item: QListWidgetItem) -> None:
        cid = item.data(Qt.ItemDataRole.UserRole)
        if cid:
            self.alertClicked.emit(cid)

    def _on_sports_context_menu(self, pos) -> None:
        """The standard Watch Alerts menu for the event's channel, carrying the
        event's own window (``record_window``), so "Record this programme" and
        the recording's Watch / Stop / Extend work as on a guide row (owner,
        2026-12-03: "it should be a standard menu")."""
        item = self._sports_list.itemAt(pos)
        cid = item.data(Qt.ItemDataRole.UserRole) if item else ""
        if not cid:
            return
        game = self._sports_rows[self._sports_list.row(item)][1]
        settings = sport_settings(getattr(self.config, "sport_settings_overrides", None))
        start, end = record_window(game, settings.get(game.sport))
        gp = self._sports_list.viewport().mapToGlobal(pos)
        self.programmeContextMenuRequested.emit(cid, start, end, game.matchup, gp.x(), gp.y())

    # ── the section's shared tick and play marker ─────────────────────────
    def _tick_other_groups(self, now) -> None:
        """The EPG tick's hook: Sports rows on the same instant as the EPG rows."""
        for row, _game in self.__dict__.get("_sports_rows", ()):
            row.refresh_time(now)
        for row in self.__dict__.get("_league_rows", ()):
            row.refresh_time(now)

    def set_playing(self, channel_id: str | None) -> None:
        super().set_playing(channel_id)
        for row, game in self.__dict__.get("_sports_rows", ()):
            row.set_playing(bool(channel_id) and any(f.channel_id == channel_id for f in game.playable))

    def sports_waiting(self) -> int:
        """How many alerted events are waiting, a league counting as one — the header's
        sports badge."""
        return len(self.__dict__.get("_sports_games", ())) + len(self.__dict__.get("_sports_leagues", ()))

