"""The Sports view's events: timed listings no game was made of.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`. One whose sport is known is
listed at the end of that sport's section ("More basketball"); the rest are the last
section, "Everything else", network by network (``event_placing.home_of`` decides, and a
label never makes one disappear). By time lists them all by start time. One on now is the
same half-height card as "Other broadcasts on now", one to come is a line; both say what
is known of the event, ask what is not, and explain themselves ("Why is this here?").

Channels showing several games at once are one line per league and start, which opens to
the channels. "Only several at once" leaves nothing else on the page.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from streamselect.core import app_tuning, sports_catalog
from streamselect.core.epg_utils import when_text
from streamselect.data.event_placing import ELSEWHERE, NOWHERE, by_line, home_of
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.chips import ToggleChip
from streamselect.gui.event_why_dialog import EventWhyDialog
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.game_card import GameLine
from streamselect.gui.qt_text_utils import escape_mnemonic
from streamselect.gui.side_list import PickerRow

#: The section's key: its heading, its collapsed state and its row in the side list.
KEY = "other"
LABEL = "Everything else"
#: How far a several-at-once line's channels sit in: past its arrow.
CARET_STEP = 20
#: The remembered "Only several at once" choice in ``Config.sports_view_state``.
ONLY_SEVERAL = "only_several"


def section_key(sport: str) -> str:
    """The collapsed state and heading of a sport's events; "" is Everything else."""
    return f"{sport}:more" if sport else KEY


def _start(group: list) -> datetime:
    return min(e.start_utc for e in group)


def section_label(sport: str) -> str:
    return f"More {sports_catalog.sport_label(sport).lower()}" if sport else LABEL


class SportsEventsMixin:
    """See the module docstring. The host supplies ``_header``, ``_folded``, ``_layout``,
    ``_by_time``, ``_found``, ``_search``, ``_broadcast_card``, ``_hidden_now``,
    ``_shown_sports``, ``_shown_broadcasts``, ``channelSelected`` and ``channelMenuRequested``."""

    _events: list = ()

    def _event_found(self, event) -> bool:
        return self._found(LABEL, event.network, event.label, event.title, *(c.name for c in event.channels))

    # ── where each goes ────────────────────────────────────────────────────

    def _events_in(self, sport: str) -> list:
        """The events listed in *sport*'s section; "" is Everything else."""
        sections, hidden = self._shown_sports(), self._hidden_now()
        return [e for e in self._events if home_of(e, sections, hidden)[0] == sport]

    def _listed_events(self) -> list:
        """Every event with a place on the page."""
        sections, hidden = self._shown_sports(), self._hidden_now()
        return [e for e in self._events if home_of(e, sections, hidden)[0] is not NOWHERE]

    def _event_label(self, event, *, sport: bool = True) -> str:
        """What is known of it: "Basketball · men's or women's?", under a sport's own
        heading without the sport. One kept out of a league the user hid says so."""
        text = event.label if sport or event.likely else (event.league or event.question)
        if event.league and event.league_key in self._hidden_now():
            text += " (hidden in your list)"
        return text

    # ── drawing ────────────────────────────────────────────────────────────

    def _render_events(self, now: datetime, folded: set) -> None:
        """Everything else; By time, every event."""
        if self._by_time:
            events = self._listed_events()
            if self._events_header("", events, folded):
                self._event_list(events, now, note=lambda e: self._event_label(e) or e.network)
            return
        events = self._events_in(ELSEWHERE)
        if not self._events_header("", events, folded):
            return
        networks: dict[str, list] = {}
        for event in events:
            networks.setdefault(event.network or "Other", []).append(event)
        for network in sorted(networks, key=str.casefold):
            key = f"{KEY}:{network}"
            self._layout.addWidget(self._header(key, network, len(networks[network]), foldable=True, sub=1,
                                                what=f"the {network} events"))
            if key not in folded:
                self._event_list(networks[network], now, note=self._event_label, sub=True)

    def _render_sports_events(self, sport: str, now: datetime, folded: set) -> None:
        """The end of a sport's section: its events that no game was made of."""
        events = self._events_in(sport)
        if self._events_header(sport, events, folded):
            self._event_list(events, now, note=lambda e: self._event_label(e, sport=False))

    def _events_header(self, sport: str, events: list, folded: set) -> bool:
        """The heading, and whether its list is to be drawn."""
        if not events:
            return False
        what = f"the {section_label(sport).lower()} list" if sport else "the events no league claimed"
        self._layout.addWidget(self._header(section_key(sport), section_label(sport), len(events),
                                            foldable=True, what=what))
        return section_key(sport) not in folded

    def _event_list(self, events: list, now: datetime, *, note: Callable, sub: bool = False) -> None:
        """Those on now as cards, then in start order a line for each to come and for each
        group of channels showing several games at once."""
        groups = by_line([e for e in events if e.several], app_tuning.span("events_same_start"))
        on_now = [e for e in events if e.start_utc <= now and not e.several]
        later = [e for e in events if e.start_utc > now and not e.several]
        if on_now:
            host = QWidget()
            grid = FlowLayout(host, spacing=8, centre=True)
            for event in on_now:
                card = self._broadcast_card(event, now, note(event))
                card.setToolTip(f"{event.reason}\nClick to see its details".strip())
                grid.addWidget(card)
            self._layout.addWidget(host)
        self._event_lines([*groups, *([e] for e in later)], note, sub)

    def _event_lines(self, groups: list[list], note: Callable, sub: bool) -> None:
        """*groups* in start order: one event each, or the channels of one several-at-once line."""
        if not groups:
            return
        host = QWidget()
        lines = QVBoxLayout(host)
        lines.setContentsMargins(self._sub_text_x if sub else 0, 0, 0, 0)
        lines.setSpacing(0)
        self._layout.addWidget(host)
        groups = sorted(groups, key=_start)
        times = [when_text(_start(g)) for g in groups]
        for i, group in enumerate(groups):
            first = i == 0 or times[i] != times[i - 1]
            if group[0].several:
                self._several_line(lines, group, times[i], first=first, times=times, note=note(group[0]))
            else:
                lines.addWidget(self._event_line(group[0], times[i], first=first, times=times, note=note(group[0])))

    def _event_line(self, event, when: str, *, first: bool, times: list, note: str) -> GameLine:
        line = GameLine(when, first=first, times=times)
        channels = "\n".join(c.name for c in event.channels)
        self._add_event_row(line, event, event.title, "\n".join(
            t for t in (event.title, f"{when} · Click to see its details", event.reason, channels) if t))
        n = len(event.channels)
        self._add_note(line, " · ".join(t for t in (note, f"{n} channels" if n > 1 else "") if t))
        return line

    def _add_event_row(self, line: GameLine, event, text: str, tip: str) -> None:
        """An event's button on *line*: a click shows its channel's details, a right-click its menu."""
        row = QPushButton(escape_mnemonic(text))
        _theme.style(row, "GAME_FEED_ROW")
        row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.setToolTip(tip)
        cid = event.channels[0].channel_id
        row.clicked.connect(lambda _=False: self.channelSelected.emit(cid))
        row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(
            lambda pos: self.channelMenuRequested.emit(cid, row.mapToGlobal(pos)))
        line.row_layout.addWidget(row, 1)

    @staticmethod
    def _add_note(line: GameLine, text: str) -> None:
        if text:
            note = QLabel(text)
            _theme.style(note, "META_HINT")
            line.row_layout.addWidget(note)

    # ── several games at once ──────────────────────────────────────────────

    @property
    def only_several(self) -> bool:
        return bool(self._state().get(ONLY_SEVERAL, False))

    def _several_chip(self) -> ToggleChip:
        chip = self.several_chip = ToggleChip("Only several at once", enabled=self.only_several)
        chip.setToolTip("Show only the channels that show more than one game at the same time")
        chip.toggled_changed.connect(self._set_only_several)
        chip.setVisible(not self.guide_shown)
        return chip

    def _set_only_several(self, on: bool) -> None:
        self._state()[ONLY_SEVERAL] = bool(on)
        self._save()
        QTimer.singleShot(0, self._render)         # not inside the clicked chip's own event

    def _render_only_several(self) -> None:
        """The page with "Only several at once" on."""
        events = [e for e in self._listed_events() if e.several]
        if events:
            self._event_lines(by_line(events, app_tuning.span("events_same_start")), self._event_label, False)
        else:
            self._message("No channel lists several games at once right now",
                          "Click Only several at once again to see everything.")

    def _several_line(self, lines: QVBoxLayout, group: list, when: str, *, first: bool, times: list,
                      note: str) -> None:
        """One line for the channels of a league and start; opened, a row for each."""
        key = (group[0].sport, group[0].league, _start(group))
        opened = key in self._several_open
        games = {game for e in group for game in e.games}
        line = GameLine(when, first=first, times=times)
        text = f"Several games at once: {len(group)} channel{'s' if len(group) != 1 else ''}"
        row = QPushButton(text + (f", {len(games)} games" if games else ""))
        _icon_utils.set_button_icon(row, "collapse" if opened else "expand")
        _theme.style(row, "GAME_FEED_ROW")
        row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.setToolTip(f"{'Collapse' if opened else 'Expand'} the list of channels showing several games at once")
        row.clicked.connect(lambda _=False: self._toggle_several(key))
        line.row_layout.addWidget(row, 1)
        self._add_note(line, note)
        lines.addWidget(line)
        if opened:
            for event in group:
                lines.addWidget(self._several_row(event, times))

    def _several_row(self, event, times: list) -> GameLine:
        line = GameLine("", first=False, times=times)
        line.row_layout.addSpacing(CARET_STEP)
        channel = event.channels[0]
        text = " · ".join(event.games) or event.title
        self._add_event_row(line, event, text, f"{text}\nClick to see its details\n{channel.name}")
        n = len(event.games)
        self._add_note(line, " · ".join(t for t in (channel.name.partition(" | ")[0],
                                                    f"{n} games" if n > 1 else "") if t))
        return line

    def _toggle_several(self, key: tuple) -> None:
        self._several_open.symmetric_difference_update({key})
        QTimer.singleShot(0, self._render)

    # ── why is this here? ──────────────────────────────────────────────────

    def why_dialog(self, channel_id: str):
        """The window explaining the event *channel_id* carries, or None when it has none."""
        for event in self._events:
            if any(c.channel_id == channel_id for c in event.channels):
                home, why = home_of(event, self._shown_sports(), self._hidden_now())
                return EventWhyDialog(event, section_label(home or ELSEWHERE), why, self)
        for item in self._shown_broadcasts():
            if any(c.channel_id == channel_id for c in item.channels):
                return EventWhyDialog(item, "Other broadcasts on now",
                                      f"It is on now and names {item.league}, but not two teams.", self)
        return None

    def show_why(self, channel_id: str) -> None:
        dialog = self.why_dialog(channel_id)
        if dialog is not None:
            dialog.exec()
            dialog.deleteLater()

    # ── the side list ──────────────────────────────────────────────────────

    def _event_rows(self, now: datetime) -> list[PickerRow]:
        """Everything else's row in the side list; a search also gives a row to each
        sport with an event found."""
        if self.picker.editing:
            return []
        rows = []
        for sport in [*(self._shown_sports() if self._search else ()), ELSEWHERE]:
            found = [e for e in self._events_in(sport) if not self._search or self._event_found(e)]
            if found:
                on_now = sum(1 for e in found if e.start_utc <= now)
                tip = f"Go to {section_label(sport)}" if sport else "Go to the events no league claimed"
                rows.append(PickerRow((KEY, sport), section_label(sport), on_now, len(found), tip=tip))
        return rows
