"""The Sports view's days to come: a section per day, its rows grouped by start time.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`. Below the games of a start
time comes the league's "game not listed" row, when channels have a game then that no
listing names: it is no game of its own, so it has no bell and sets off no alert.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional, Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from streamselect.core.epg_utils import browse_day_separator_label, fmt_time, to_local
from streamselect.data.games_alerts import alerts_for
from streamselect.data.games_broadcasts import is_unlisted
from streamselect.gui import theme as _theme
from streamselect.gui.game_card import GameLine
from streamselect.gui.sidebar.base import GroupHeading
from streamselect.gui.sports_view_headers import alert_count_chip

#: How many of a "game not listed" row's channels its tooltip names.
_NAMED = 12


class SportsDaysMixin:
    """See the module docstring. The host supplies ``_header``, ``_folded``, ``_game_row``,
    ``_hidden_now``, ``_layout``, ``_sub_text_x`` and ``_alerts``."""

    _unlisted: list

    def _unlisted_of(self, league_key: Optional[str] = None) -> list:
        """The games to come that nothing names, of one league or of every one shown."""
        now, hidden = self._clock(), self._hidden_now()
        return [b for b in self._unlisted if b.start_utc > now and b.league_key not in hidden
                and league_key in (None, b.league_key)]

    def _unnamed_leagues(self, sport: str) -> set[str]:
        """The leagues of *sport* with a game on or to come that nothing names."""
        on = [b for b in self._shown_broadcasts() if is_unlisted(b)]
        return {b.league for b in [*self._unlisted_of(), *on] if b.sport == sport}

    def _unlisted_row(self, b, into: QVBoxLayout, *, first: bool, label: str = "",
                      times: Optional[list] = None) -> None:
        """"NFL football, game not listed · 17 channels", its channels in the tooltip."""
        n = len(b.channels)
        row = QLabel(f"{b.title} · {n:,} channel{'' if n == 1 else 's'}")
        _theme.style(row, "GAME_ROW_PAST")
        names = [c.name for c in b.channels[:_NAMED]] + ([f"and {n - _NAMED:,} more"] if n > _NAMED else [])
        row.setToolTip("These channels list a game then, but not which one:\n" + "\n".join(names))
        row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.unlisted = b
        line = GameLine(fmt_time(b.start_utc), first=first, times=times)
        line.row_layout.addWidget(row, 1)
        if label:
            league = QLabel(label)
            _theme.style(league, "TEXT_SM_MUTED")
            line.row_layout.addWidget(league)
        into.addWidget(line)

    @staticmethod
    def _day_label(start_utc: datetime, now: datetime) -> str:
        return browse_day_separator_label(start_utc, now, today="Today")      # SV-Q44

    def _day_sections(self, prefix: str, later: list, now: datetime, folded: set, *,
                      sub: int = 0, label_of: Optional[Callable] = None, unlisted: Sequence = ()) -> None:
        days: dict = {}
        for g in sorted(later, key=lambda g: g.start_utc):
            days.setdefault(to_local(g.start_utc).date(), []).append(g)
        nameless: dict = {}
        for b in unlisted:
            nameless.setdefault(to_local(b.start_utc).date(), []).append(b)
        for day in sorted(days.keys() | nameless.keys()):
            gs, others = days.get(day, []), nameless.get(day, [])
            key = f"{prefix}:day:{day.isoformat()}"
            band = self._header(key, self._day_label((gs or others)[0].start_utc, now), len(gs) or None, foldable=True, sub=sub)
            self._layout.addWidget(band)
            alerted = sum(1 for g in gs if alerts_for(g, self._alerts))
            if key in folded and alerted:
                self._alert_count(band, len(gs), alerted)
            if key not in folded:
                self._time_groups(gs, playable=False, label_of=label_of, sub=bool(sub), unlisted=others)

    def _alert_count(self, band: QWidget, total: int, alerted: int) -> None:
        """A collapsed day with alerted games says so in its count: "12 (bell) 1", the
        bell in a set alert's colour (owner, 2026-11-18). Open, the rows show it."""
        heading = band.findChild(GroupHeading)
        chip = alert_count_chip(total, alerted)
        lay = heading.layout()
        lay.insertWidget(lay.indexOf(heading.count_label) + 1, chip)
        heading.count_label.hide()
        band.alert_chip = chip

    def _time_groups(self, games: list, *, playable: bool,
                     label_of: Optional[Callable] = None, sub: bool = False,
                     unlisted: Sequence = ()) -> None:
        """Rows grouped by start time, the time shown once per group, every other
        group on a very faint tint (SV-Q45-Q47), starting with the first, so the
        first rows stand apart from the heading above them (owner, 2026-11-18).
        *games* arrive in display order. *unlisted* are the games nothing names, each
        below the ones that start when it does.

        ``sub``: the rows sit under a sub-heading (Finished's days, a league's days)
        and line up under its TEXT (owner report 2026-11-14), measured off the
        heading just built rather than summed from its margins."""
        host = self._layout
        times = sorted({fmt_time(g.start_utc) for g in [*games, *unlisted]}) if sub else None
        if sub:
            box = QWidget()
            host = QVBoxLayout(box)
            host.setContentsMargins(self._sub_text_x, 0, 0, 0)
            host.setSpacing(0)
            self._layout.addWidget(box)
        groups: dict = {}
        for g in sorted(games, key=lambda g: (g.sport, g.league, g.title)):
            groups.setdefault(g.start_utc, []).append(g)
        starts = list(dict.fromkeys(g.start_utc for g in games))
        nameless: dict = {}
        for b in unlisted:
            nameless.setdefault(b.start_utc, []).append(b)
        if nameless:
            starts = sorted({*starts, *nameless})
        for i, start in enumerate(starts):
            group = QWidget()
            group.setObjectName("gameTimeGroup")
            if i % 2 == 0:
                group.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                _theme.style(group, "GAME_TIME_GROUP")
            col = QVBoxLayout(group)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(0)
            for j, g in enumerate(groups.get(start, [])):
                # A finished game is never openable: its channels have moved on to
                # whatever is on now (owner, 2026-11-13 for earlier days, 2026-11-17
                # for today's). Right-click brings one back if it is still on.
                openable = not playable
                self._game_row(g, col, first=j == 0, playable=playable, openable=openable,
                               label=label_of(g) if label_of else "", times=times)
            for b in nameless.get(start, []):
                self._unlisted_row(b, col, first=not col.count(), label=label_of(b) if label_of else "", times=times)
            host.addWidget(group)
