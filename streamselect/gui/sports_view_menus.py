"""The one right-click menu of the Sports page, and what it does.

Every card and line of the page has the same menu (owner, 2026-12-31: "shouldn't all SPORTS
use the same menu?"): what can be said about the game (finished, nothing showing, not this
game, what game it is, why it is here), its alerts and recording when it is a game with two
teams, then the app's own items for its channel (``channel_menu``, surface
``sports_event``). The host builds that second half off the UI thread, so the page hands it
the first as a *lead*: a function that fills the menu and returns the channel items it
already covers.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from typing import Callable, Optional

from PyQt6 import sip
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QMenu

from streamselect.core import sports_catalog
from streamselect.core.games.listing_text import norm
from streamselect.data.event_answers import FINISHED, SET, EventAnswer
from streamselect.data.event_placing import ELSEWHERE, EventDTO, event_feeds, event_game, event_key, home_of, section_words, sides_of
from streamselect.data.games_alerts import alerts_for
from streamselect.data.games_read import OVER, GameDTO, arrange_feeds, best_feed, game_state
from streamselect.gui.alert_menu import add_alert_actions
from streamselect.gui.event_why_dialog import EventWhyDialog
from streamselect.gui.game_card import add_state_actions
from streamselect.gui.what_game_dialog import PageFacts, WhatGameDialog

#: The channel items a game's own recording items stand in for.
_COVERED = ("record", "record_window")


class SportsMenusMixin:
    """See the module docstring. The host supplies ``_run_data``, ``_state_written``,
    ``_write_failed``, ``_report``, ``_unreport``, ``_raw``, ``_events`` and the picking
    mixin's ``_hidden_now``, ``_shown_sports``, ``_leagues_of``."""

    _lead: Optional[tuple[str, Callable]] = None

    # ── handing the menu to the host ───────────────────────────────────────

    def _ask_menu(self, channel_id: str, at: QPoint, lead: Callable) -> None:
        self._lead = (channel_id, lead)
        self.channelMenuRequested.emit(channel_id, at)

    def menu_lead(self, channel_id: str) -> Optional[Callable]:
        """The first half of the menu just asked for on *channel_id*."""
        cid, lead = self._lead or ("", None)
        return lead if cid == channel_id else None

    # ── the first half ─────────────────────────────────────────────────────

    def _add_about(self, menu: QMenu, item, *, can_set: bool = True) -> None:
        """What game it is, and why it is here."""
        menu.addSeparator()
        if can_set:
            act = menu.addAction("What game is this?…")
            act.setToolTip("Say what sport, league or tournament, and teams it is. It changes this game only.")
            act.triggered.connect(lambda: self.ask_what_game(item))
        act = menu.addAction("Why is this here?…")
        act.setToolTip("What the app worked out about it, and from which listings")
        act.triggered.connect(lambda: self.show_why(item))

    def _card_menu(self, card, at: QPoint) -> None:
        """A game card's menu."""
        feed = best_feed(card.game)

        def lead(menu: QMenu) -> tuple:
            if sip.isdeleted(card):                # the page was redrawn before the menu opened
                return ()
            card.destroyed.connect(menu.close)     # and never outlives the card it acts on
            card.build_context_menu(menu)
            self._add_about(menu, card.game, can_set=not card.game.replay)
            return _COVERED
        self._ask_menu(feed.channel_id, at, lead)

    def _game_menu(self, game: GameDTO, at: QPoint, bell, *, still_on: bool = False) -> None:
        """A later or finished game's menu, on its line: "Not finished" first when it may
        still be on, then the bell's alerts and recording."""
        def lead(menu: QMenu) -> tuple:
            if sip.isdeleted(bell):
                return ()
            bell.destroyed.connect(menu.close)
            if still_on:
                self._add_not_finished(menu, game)
                menu.addSeparator()
            bell.fill_menu(menu)
            self._add_about(menu, game, can_set=not game.replay)
            return _COVERED if game_state(game, self._clock(), self.sports[game.sport]) != OVER else ()
        self._ask_menu(best_feed(game).channel_id, at, lead)

    def _event_menu(self, item, channel_id: str, at: QPoint) -> None:
        """An event's or broadcast's menu, on one of its channels."""
        shown = self._as_game(item)
        feed = next(f for f in shown.feeds if f.channel_id == channel_id)
        started = item.start_utc <= self._clock()

        def lead(menu: QMenu) -> tuple:
            if started:
                add_state_actions(menu, lambda: self._finish_event(item), feed, lambda kind, on: (
                    self._report if on else self._unreport)(shown, feed, kind))
            self._add_about(menu, item, can_set=isinstance(item, EventDTO) and not item.several)
            game = event_game(item) if isinstance(item, EventDTO) else None
            if game is not None:
                menu.addSeparator()
                add_alert_actions(menu, game, alerts_for(game, self._alerts), lambda kind, side, on, scope: (
                    self._set_alert(game, kind, side, on, scope)))
            return ()
        self._ask_menu(channel_id, at, lead)

    # ── reports on an event's channels ─────────────────────────────────────

    def _as_game(self, item) -> GameDTO:
        """An event as the game its channel reports are kept for: the same reports, counted
        and shown the same way as a game's. Its title stands for the teams."""
        game = GameDTO(0, item.sport, item.league, item.title, "", item.start_utc, 1, False, 1, event_feeds(item))
        ranked = arrange_feeds(game, (self.config.game_channel_prefs or {}).get(item.league_key, {}), self._history, self._clock(),
                               self.sports.get(item.sport))
        return replace(ranked, feeds=(*ranked.feeds, *ranked.hidden))     # an event never loses a channel

    def _with_reports(self, item) -> tuple:
        """``(item with its reported channels last, {channel id: its report})``."""
        feeds = self._as_game(item).feeds
        by_id = {c.channel_id: c for c in item.channels}
        return (replace(item, channels=tuple(by_id[f.channel_id] for f in feeds)),
                {f.channel_id: f for f in feeds if f.report or f.reported_before})

    # ── the user's answers ─────────────────────────────────────────────────

    def _write(self, what: str, write: Callable) -> None:
        self._run_data(write, lambda _r: self._state_written(), on_error=lambda exc: self._write_failed(what, exc))

    def _finish_event(self, item) -> None:
        """"Mark as finished": it leaves the page, and Your answers can bring it back."""
        answer = EventAnswer(FINISHED, item.title, item.start_utc, self._clock(), key=event_key(item.title),
                             sport=item.sport, league=item.league, channels=len(item.channels))
        self._write("Mark as finished", lambda data: data.sports.save_answers([answer]))

    def ask_what_game(self, item) -> None:
        """Open "What game is this?" on an event or a game, once the earlier answers are read."""
        self._run_data(lambda data: data.sports.answers(), lambda answers: self._open_what_game(item, answers or []),
                       on_error=lambda exc: self._write_failed("your answer", exc))

    def _open_what_game(self, item, answers: list) -> None:
        dialog = self.what_game_dialog(item, answers)
        if dialog.exec():
            answer = dialog.answer(self._clock())
            if dialog.undone:
                self._write("your answer", lambda data: data.sports.remove_answers([answer.id]))
            else:
                self._write("your answer", lambda data: data.sports.save_answers([answer]))
        dialog.deleteLater()

    def what_game_dialog(self, item, answers: list) -> WhatGameDialog:
        is_game = isinstance(item, GameDTO)
        given = -item.id if is_game else item.answer_id
        earlier = next((a for a in answers if given > 0 and a.id == given), None)
        why = ""
        if earlier is None:
            if is_game:
                title, teams = f"{item.team_a} vs. {item.team_b}", (item.team_a, item.team_b)
                was, channels = f"{sports_catalog.sport_label(item.sport)} · {item.league_label}", len(item.playable)
            else:
                title, teams, was, channels = item.title, sides_of(item.title), item.label, len(item.channels)
                why = next((f.why for f in reversed(item.facts) if f.answer.startswith(("Not known", "Likely"))), "")
            start = EventAnswer(SET, title, item.start_utc, self._clock(), key=event_key(title), sport=item.sport,
                                league=item.league, team_a=teams[0] or "", team_b=teams[1] or "", was=was,
                                channels=channels)
        else:
            start = earlier
        details: dict[str, list] = defaultdict(list)
        for a in answers:
            if a.detail and a.detail not in details[f"{a.sport}/{a.league}"]:
                details[f"{a.sport}/{a.league}"].append(a.detail)
        leagues = {sp.key: [lg.name for lg in sp.leagues] for sp in sports_catalog.sports()}
        for sport, names in self._leagues_of().items():
            leagues[sport] = [*leagues.get(sport, ()), *names]
        for a in answers:                          # the names typed before
            if a.sport and a.league and a.league not in leagues.get(a.sport, ()):
                leagues[a.sport] = [*leagues.get(a.sport, ()), a.league]
        also: dict[tuple[str, str], str] = {}     # the nickname last given for each team
        for a in answers:
            for team, name in ((a.team_a, a.also_a), (a.team_b, a.also_b)):
                if team and name:
                    also.setdefault((f"{a.sport}/{a.league}", norm(team)), name)
        page = PageFacts(self._shown_sports(), self._hidden_now(), leagues, self._teams, details, also)
        return WhatGameDialog(start, page, why=why, full=is_game and earlier is None,
                              changing=earlier is not None, parent=self)

    # ── why is this here? ──────────────────────────────────────────────────

    def why_dialog(self, item) -> EventWhyDialog:
        """The window explaining an event, a broadcast or a game."""
        if isinstance(item, GameDTO):
            return EventWhyDialog(item, f"{sports_catalog.sport_label(item.sport)}, {item.league_label}",
                                  "Its league and both teams are known.", self)
        if isinstance(item, EventDTO):
            home, why = home_of(item, self._shown_sports(), self._hidden_now(), self._set_games())
            return EventWhyDialog(item, section_words(home or ELSEWHERE), why, self)
        return EventWhyDialog(item, "Other broadcasts on now",
                              f"It is on now and names {item.league_label}, but not two teams.", self)

    def show_why(self, item) -> None:
        dialog = self.why_dialog(item)
        dialog.exec()
        if dialog.wants_change:
            self.ask_what_game(item)
        dialog.deleteLater()

    def _set_games(self) -> set[int]:
        """The answers that made a game now on the page."""
        return {-g.id for g in self._raw if g.set_by_user}
