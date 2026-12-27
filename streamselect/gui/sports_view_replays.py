"""The Sports view's replays: listings of a game that has been played already.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`. With **Show replays** on,
those on now come after the live games in On now, saying REPLAY in grey (SX-Q1, Q2);
nothing counts them. A finished game always says when its next replay is (SX-Q3).
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PyQt6.QtWidgets import QPushButton

from streamselect.core.epg_utils import browse_day_separator_label, fmt_time
from streamselect.data.games_read import ENDING, ON_NOW, OVER, GameDTO, best_feed, game_state
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.chips import ToggleChip

#: The remembered choice in ``Config.sports_view_state``.
STATE_KEY = "replays"


def _pair(g: GameDTO) -> tuple:
    return g.league_key, frozenset((g.team_a, g.team_b))


class SportsReplaysMixin:
    """See the module docstring. The host supplies ``_state``, ``_save``, ``_render``, ``_arranged``,
    ``_hidden_now``, ``_toggle_open``, ``_clock``, ``sports``, ``_raw`` and ``playRequested``."""

    _raw_replays: list = []

    @property
    def show_replays(self) -> bool:
        return bool(self._state().get(STATE_KEY, False))

    def _replays_chip(self) -> ToggleChip:
        chip = self.replays_chip = ToggleChip("Show replays", enabled=self.show_replays)
        chip.setToolTip("Also show replays that are on now, after the live games")
        chip.toggled_changed.connect(self._set_show_replays)
        chip.setVisible(not self.guide_shown)          # the guide has only games still to play
        return chip

    def _set_show_replays(self, on: bool) -> None:
        self._state()[STATE_KEY] = bool(on)
        self._save()
        self._render()

    def _read_replays(self, now: datetime) -> None:
        """Before each redraw: the replays on now, and each finished game's next one."""
        replays = sorted((g for g in self._arranged(self._raw_replays) if g.sport in self.sports
                          and game_state(g, now, self.sports[g.sport]) != OVER), key=lambda g: g.start_utc)
        self._replays_now = [(g, s) for g in replays
                             if (s := game_state(g, now, self.sports[g.sport])) in (ON_NOW, ENDING)]
        played: dict[tuple, list] = {}
        for g in self._raw:
            played.setdefault(_pair(g), []).append(g)
        self._next_replay: dict[tuple, GameDTO] = {}
        for r in replays:
            before = [g for g in played.get(_pair(r), ()) if g.start_utc < r.start_utc]
            if before:                   # teams that met twice: it is the latest one again
                last = max(before, key=lambda g: g.start_utc)
                self._next_replay.setdefault((_pair(last), last.start_utc), r)

    def _replays_on(self, league_key: Optional[str] = None) -> list:
        """``(game, state)`` of the replays to list in On now, of one league or of every one shown."""
        if not self.show_replays:
            return []
        hidden = self._hidden_now()
        return [(g, s) for g, s in self._replays_now
                if g.league_key not in hidden and league_key in (None, g.league_key)]

    def _replay_of(self, g: GameDTO) -> Optional[GameDTO]:
        return self._next_replay.get((_pair(g), g.start_utc))

    def _replay_button(self, replay: GameDTO, now: datetime) -> QPushButton:
        """"Replay today 5:30 PM": opens its channels, or plays it when it is on."""
        on = replay.start_utc <= now
        day = browse_day_separator_label(replay.start_utc, now, today="Today").split(" · ")[0]
        day = day.lower() if day in ("Today", "Tomorrow") else day
        button = QPushButton("Replay on now" if on else f"Replay {day} {fmt_time(replay.start_utc)}")
        button.setFlat(True)
        _theme.style(button, "LINK_BTN_SM")
        feed = best_feed(replay)
        if on:
            _icon_utils.set_button_icon(button, "play")
            button.setToolTip(f"Play the replay on {feed.title}")
            button.clicked.connect(lambda: self.playRequested.emit(feed.channel_id))
        else:
            button.setToolTip("Collapse its channel list" if self._is_open(replay)
                              else "List every channel that will show the replay")
            button.clicked.connect(lambda: self._toggle_open(replay))
        return button
