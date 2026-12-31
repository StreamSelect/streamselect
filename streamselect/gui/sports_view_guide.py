"""The Sports view as a guide: every ticked sport's games mixed on one clock.

Design "Sports schedule as a guide" (SG-Q1-Q9, owner 2026-12-26). ``SportsGuideMixin``
is mixed into ``SportsView``: List | Guide in the toolbar, what goes on the guide
(``sports_guide``), and going to a game from the side list. Finished games and
everything that is not a game stay in the list.
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtWidgets import QBoxLayout, QFrame, QScrollArea, QScrollBar, QWidget

from streamselect.core import app_tuning
from streamselect.core.guide_shows import half_hour_of
from streamselect.data.games_alerts import alerts_for
from streamselect.data.games_read import OVER, best_feed, game_state
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui.chips import ToggleChip, chip_track
from streamselect.gui.hours_axis import CLOCK_H
from streamselect.gui.sports_guide import GameBox, SportsGuide
from streamselect.gui.sports_view_events import KEY as EVENTS_KEY

#: Where ``sports_view_state`` keeps which of the two is shown.
_VIEW = "view"
LIST, GUIDE = "list", "guide"
#: Under this width there is no room for the side list, nor for the toolbar on one line.
NARROW_PX = 700


class SportsGuideMixin:
    """SportsView's guide."""

    def _init_guide(self) -> QScrollBar:
        """The bar that scrolls the hours. It outlives each redraw, which so stays at its hour."""
        self.guide: SportsGuide | None = None
        self._channels_at = 0                    # how far the open card's channels are scrolled
        self.hours_bar = QScrollBar(Qt.Orientation.Horizontal)
        self.hours_bar.setToolTip("Scroll to later games")
        self.hours_bar.setAccessibleName("Scroll to later games")
        self.hours_bar.hide()
        self._scroll.verticalScrollBar().valueChanged.connect(self._keep_clock)
        return self.hours_bar

    @property
    def guide_shown(self) -> bool:
        return self._state().get(_VIEW) == GUIDE

    def _view_track(self) -> QWidget:
        self.list_chip = ToggleChip("List", segment="first", enabled=not self.guide_shown)
        self.guide_chip = ToggleChip("Guide", segment="last", enabled=self.guide_shown)
        self.list_chip.setToolTip("Games by sport and league, with the finished ones and other broadcasts")
        self.guide_chip.setToolTip("Every game on now or still to come, of every sport, along the hours")
        self.list_chip.clicked.connect(lambda: self._show_view(LIST))
        self.guide_chip.clicked.connect(lambda: self._show_view(GUIDE))
        return chip_track(self.list_chip, self.guide_chip)

    def _with_views(self, orders: QWidget, shows: QWidget) -> QWidget:
        """The toolbar: List | Guide, then its two groups of controls."""
        box = QWidget()
        row = QBoxLayout(QBoxLayout.Direction.LeftToRight, box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self._view_track(), 0, Qt.AlignmentFlag.AlignLeft)
        row.addWidget(orders, 1)
        row.addWidget(shows)
        self._fit_toolbar(row)
        return box

    def _fit_toolbar(self, row: QBoxLayout | None = None) -> None:
        """Where they don't fit beside List | Guide, the controls go under it."""
        if row is None and self.toolbar is not None:
            row = self.toolbar.layout()
        if row is not None:
            parts = [row.itemAt(i).widget().sizeHint().width() for i in range(row.count())]
            edges = self._layout.contentsMargins()
            room = self._scroll.viewport().width() - edges.left() - edges.right()
            down = self.width() < NARROW_PX or sum(parts) + row.spacing() * (len(parts) - 1) > room
            row.setDirection(QBoxLayout.Direction.TopToBottom if down else QBoxLayout.Direction.LeftToRight)

    def _show_view(self, view: str) -> None:
        self._state()[_VIEW] = view
        self._save()
        self._scroll.verticalScrollBar().setValue(0)
        QTimer.singleShot(0, self._render)       # not inside the clicked chip's own event

    # ── drawing ────────────────────────────────────────────────────────────

    def _render_guide(self, games: list, now: datetime) -> None:
        """*games* on now or still to come; those that start together with the leagues you
        watch most first, as the list has them."""
        on_now, later, _finished = self._split(games, now)
        if not on_now and not later:
            self._message("No games on now or coming up", "Finished games are in the list.")
            return
        leagues = self._ranked(sorted({g.league_key for g in games}), lambda k: self._watch.get(k, (frozenset(), 0)))   # keys as your order has them
        coming = sorted([g for g, _state in on_now] + later, key=lambda g: (g.start_utc, leagues.index(g.league_key), g.title))
        states = {id(g): state for g, state in on_now}
        boxes, card, opened = [], None, None
        for g in coming:
            on, stop = id(g) in states, g.start_utc + self.sports[g.sport].usual_length
            bell = None if on else self._alert_bell(g)
            boxes.append(GameBox(g, on, max(stop, now), bool(alerts_for(g, self._alerts)), bell,
                                 self._recording_tag(g, bell if bell is not None else self._alert_bell(g))))
            if on and self._is_open(g):
                card, opened = self._card(g, states[id(g)], now, expanded=True, wrap=self._few_at_once), g
                close = _icon_utils.icon_button("close", "Close this game (Esc)")
                close.clicked.connect(self.close_game)
                card.tags.addWidget(close)
        # From when the games on now began: all of each shows, and the line how far along it is.
        back = now - half_hour_of(min([now] + [g.start_utc for g, _state in on_now]))
        guide = self.guide = SportsGuide(boxes, now, back, self.hours_bar, card, opened)
        guide.toggled.connect(self._toggle_open)
        guide.played.connect(self._play_game)
        guide.menuRequested.connect(lambda game, at: self._game_menu(game, at, self._alert_bell(game)))
        self._layout.addWidget(guide)

    def _few_at_once(self, channels) -> QWidget:
        """The open card's channel list, some rows tall: the rest scroll inside it."""
        most = app_tuning.value("sports_guide_channels")
        if len(channels.rows) <= most:
            return channels
        area = QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(channels)
        rows = channels.rows[:most]
        area.setFixedHeight(sum(r.sizeHint().height() for r in rows) + channels.layout().spacing() * (most - 1))
        bar = area.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, _high: bar.setValue(self._channels_at))   # as before the redraw
        bar.actionTriggered.connect(lambda _action: self._channels_scrolled(bar.sliderPosition()))
        return area

    def _channels_scrolled(self, to: int) -> None:
        self._channels_at = to

    def _keep_clock(self, *_args) -> None:
        if self.guide is not None:
            self.guide.keep_clock(-self.guide.mapTo(self._scroll.viewport(), QPoint(0, 0)).y())

    # ── what a click does ──────────────────────────────────────────────────

    def close_game(self) -> None:
        """Close the card open in the guide, if one is."""
        box = self.guide.open_box if self.guide is not None else None
        if box is not None:
            self._toggle_open(box.game)

    def _play_game(self, game) -> None:
        feed = best_feed(game)
        if feed is not None:
            self.playRequested.emit(feed.channel_id)

    def _in_guide(self, key: tuple) -> bool:
        """Whether the guide has what a row of the side list leads to."""
        game = None if key[0] in (EVENTS_KEY, "broadcast") else self._game_of(key)
        return game is not None and game_state(game, self._clock(), self.sports[game.sport]) != OVER

    def _guide_jump(self) -> None:
        """Bring the game jumped to into view."""
        game = self._game_of(self._jump)
        top = self.guide.top_of(game) if game is not None else None
        if top is not None:
            self._body.layout().activate()
            self.guide.show_game(game)
            self._scroll_target = max(0, self.guide.y() + top - CLOCK_H)
