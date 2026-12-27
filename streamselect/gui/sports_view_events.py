"""The Sports view's last section, "Everything else": timed events no league claimed.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`. By sport lists them network
by network; By time lists them all by start time, each naming its network. One on now is
the same half-height card as "Other broadcasts on now"; one to come is a line, and a
click shows its channel's details.
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from streamselect.core.epg_utils import fmt_time, is_local_today, local_weekday
from streamselect.gui import theme as _theme
from streamselect.gui.broadcast_card import BroadcastCard
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.game_card import GameLine
from streamselect.gui.side_list import PickerRow

#: The section's key: its heading, its collapsed state and its row in the side list.
KEY = "other"
LABEL = "Everything else"


def _when(start: datetime) -> str:
    return fmt_time(start) if is_local_today(start) else f"{local_weekday(start)[:3]} {fmt_time(start)}"


class SportsEventsMixin:
    """See the module docstring. The host supplies ``_header``, ``_folded``, ``_layout``,
    ``_by_time``, ``_found``, ``_search``, ``playRequested`` and ``channelSelected``."""

    _events: list = ()

    def _event_found(self, event) -> bool:
        return self._found(LABEL, event.league, event.title, *(c.name for c in event.channels))

    def _render_events(self, now: datetime, folded: set) -> None:
        if not self._events:
            return
        self._layout.addWidget(self._header(KEY, LABEL, len(self._events), foldable=True,
                                            what="the events no league claimed"))
        if KEY in folded:
            return
        if self._by_time:
            self._event_list(self._events, now, network=True)
            return
        networks: dict[str, list] = {}
        for event in self._events:
            networks.setdefault(event.league or "Other", []).append(event)
        for network in sorted(networks, key=str.casefold):
            key = f"{KEY}:{network}"
            self._layout.addWidget(self._header(key, network, len(networks[network]), foldable=True, sub=1,
                                                what=f"the {network} events"))
            if key not in folded:
                self._event_list(networks[network], now, network=False)

    def _event_list(self, events: list, now: datetime, *, network: bool) -> None:
        """Those on now as cards, then a line for each to come."""
        on_now = [e for e in events if e.start_utc <= now]
        later = [e for e in events if e.start_utc > now]
        if on_now:
            host = QWidget()
            grid = FlowLayout(host, spacing=8, centre=True)
            for event in on_now:
                card = BroadcastCard(event, now, meta=event.league if network else "")
                card.play.connect(self.playRequested)
                grid.addWidget(card)
            self._layout.addWidget(host)
        if not later:
            return
        host = QWidget()
        lines = QVBoxLayout(host)
        lines.setContentsMargins(0 if network else self._sub_text_x, 0, 0, 0)
        lines.setSpacing(0)
        times = [_when(e.start_utc) for e in later]
        for i, event in enumerate(later):
            lines.addWidget(self._event_line(event, times[i], first=i == 0 or times[i] != times[i - 1],
                                             times=times, network=network))
        self._layout.addWidget(host)

    def _event_line(self, event, when: str, *, first: bool, times: list, network: bool) -> GameLine:
        line = GameLine(when, first=first, times=times)
        row = QPushButton(event.title.replace("&", "&&"))
        _theme.style(row, "GAME_FEED_ROW")
        row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        channels = "\n".join(c.name for c in event.channels)
        row.setToolTip(f"{event.title}\n{when} · Click to see its details\n{channels}")
        row.clicked.connect(lambda _=False, cid=event.channels[0].channel_id: self.channelSelected.emit(cid))
        line.row_layout.addWidget(row, 1)
        notes = [event.league] if network else []
        if len(event.channels) > 1:
            notes.append(f"{len(event.channels)} channels")
        if notes:
            note = QLabel(" · ".join(notes))
            _theme.style(note, "TEXT_SM_MUTED")
            line.row_layout.addWidget(note)
        return line

    def _event_rows(self, now: datetime) -> list[PickerRow]:
        """The section's row in the side list; while searching, only when it has a match."""
        found = [e for e in self._events if not self._search or self._event_found(e)]
        if not found or self.picker.editing:
            return []
        on_now = sum(1 for e in found if e.start_utc <= now)
        return [PickerRow((KEY, ""), LABEL, on_now, len(found), tip="Go to the events no league claimed")]
