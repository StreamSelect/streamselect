"""One watchlist item as a card, in the Sports cards' look: green while something is on.

A term that names one show ("Jeopardy!") is one block: how far in it is, the channel it
would play on, when it is on next. A term that finds several ("Mexico") lists each show
with its own time and channel. "+7" on a line opens that show's channels underneath,
where one can be made the preferred channel for the show.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Iterable

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from streamselect.core.epg_utils import fmt_time, is_local_today, local_weekday, remaining_str
from streamselect.core.guide_shows import Airing, GuideChannel, WatchedShow, show_key
from streamselect.gui import cursor_affordance, icons
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.badge_utils import make_region_chip
from streamselect.gui.chip_row import MiddleElideLabel
from streamselect.gui.detail_chips import make_chip
from streamselect.gui.game_card import CARD_WIDTH, PlayLine, _add_in_slot, chip_slots, fps_chip, quality_chip
from streamselect.gui.guide_rows import CHANNEL, GuideRow
from streamselect.gui.progress_paint import ProgressBar, elapsed_pct

#: Shows a card lists before "3 more shows".
SHOWS_LISTED = 4
CARD_SPACING = 10
#: A card with a channel list or its rule open takes the room of two.
OPEN_WIDTH = 2 * CARD_WIDTH + CARD_SPACING
#: The key, in a card's opened set, of the shows past :data:`SHOWS_LISTED`.
MORE_SHOWS = "*"


def when_text(start: datetime) -> str:
    """"8:00 PM" today, "Tue 8:00 PM" on another day."""
    return fmt_time(start) if is_local_today(start) else f"{local_weekday(start)[:3]} {fmt_time(start)}"


def _label(text: str, role: str) -> QLabel:
    label = QLabel(text)
    _theme.style(label, role)
    return label


def _name(text: str, *, bright: bool) -> MiddleElideLabel:
    label = MiddleElideLabel(text, color_token="COLOR_TEXT_HI" if bright else "COLOR_TEXT")
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


def _measured(channel: GuideChannel) -> QWidget | None:
    """The channel's quality chip, saying in its tooltip what it was measured at."""
    if not channel.quality:
        return None
    chip = quality_chip(channel.quality, channel.verified)
    chip.setToolTip(channel.quality_tip)
    return chip


class WatchChannelRow(QWidget):
    """One channel showing a show: where from, its name, PREFERRED, what it really plays."""

    def __init__(self, card: "WatchCard", airing: Airing, channel: GuideChannel, *, preferred: bool,
                 live: bool, slots: dict):
        super().__init__()
        self.channel = channel
        self._card, self._airing, self._preferred, self._live = card, airing, preferred, live
        self.setObjectName("gameChannelRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        _theme.style(self, "GAME_CHANNEL_ROW")
        cursor_affordance.set_clickable(self, True)
        self.setToolTip(f"Click to {'play' if live else 'see its details'}\n{channel.name or channel.title}")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 1, 2, 1)
        row.setSpacing(4)
        _add_in_slot(row, make_region_chip(channel.region, self) if channel.region else None, slots["region"])
        row.addWidget(_name(channel.title, bright=live), 1)
        self.pref_chip = make_chip("PREFERRED", "COLOR_TEXT_HI" if preferred else "COLOR_MUTED",
                                   dashed=not preferred, selected=preferred)
        self.pref_chip.setToolTip(f"Your preferred channel for {airing.title}. Click to let the app choose"
                                  if preferred else f"Always watch {airing.title} on this channel")
        self.pref_chip.clicked.connect(
            lambda: card.preferRequested.emit(airing.title, "" if preferred else channel.id))
        keep = self.pref_chip.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.pref_chip.setSizePolicy(keep)
        self.pref_chip.setVisible(preferred)
        row.addWidget(self.pref_chip)
        _add_in_slot(row, _measured(channel), slots["tier"])
        _add_in_slot(row, fps_chip(channel.fps) if channel.fps else None, slots["fps"])

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.pref_chip.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.pref_chip.setVisible(self._preferred)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._card.chose(self.channel, self._live)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._card.open_menu(self._airing, self.channel, event.globalPos())


class WatchCard(QFrame):
    """See the module docstring. The view owns what each signal does."""

    playRequested = pyqtSignal(str)              # channel id
    picked = pyqtSignal(str)                     # channel id: show its details
    preferRequested = pyqtSignal(str, str)       # show title, channel id ("" clears it)
    menuRequested = pyqtSignal(object, QPoint)   # GuideRow (the show on that channel), where
    openChanged = pyqtSignal(str, bool)          # show key (or MORE_SHOWS), open
    searchRequested = pyqtSignal(str)
    removeRequested = pyqtSignal(str)

    def __init__(self, term: str, shows: Iterable[WatchedShow], now: datetime, *, preferred: dict,
                 opened: set[str] = frozenset(), parent=None):
        super().__init__(parent)
        self.term, self.shows = term, list(shows)
        self.on_now = any(s.on_now for s in self.shows)
        self._now, self._preferred, self._opened = now, preferred, set(opened)
        self._bars: list[tuple[ProgressBar, Airing]] = []
        self._left: list[tuple[QLabel, Airing]] = []
        self.lines: list[PlayLine] = []
        self.channel_rows: list[WatchChannelRow] = []
        self.setObjectName("gameCard")
        for name, on in (("selected", False), ("certain", True), ("playing", False), ("alertOn", self.on_now)):
            self.setProperty(name, "true" if on else "false")
        _theme.style(self, "GAME_CARD")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 10, 12, 10)
        self._layout.setSpacing(5)
        self._build()
        self.sync_width()

    # ── building ───────────────────────────────────────────────────────────

    @property
    def one_show(self) -> bool:
        """Whether the term simply names the one show it finds."""
        return len(self.shows) == 1 and self.shows[0].key == show_key(self.term)

    def _build(self) -> None:
        top = QHBoxLayout()
        top.setSpacing(6)
        if self.on_now:
            top.addWidget(_label(f"{icons.status_dot_icon} ON NOW", "GAME_LIVE_TAG"))
            if self.one_show:
                top.addWidget(self._time_left(self.shows[0].on_now))
        elif self.shows:
            top.addWidget(_label(when_text(self.shows[0].first.start), "TEXT_SM_MUTED"))
        else:
            top.addWidget(_label("Nothing scheduled", "TEXT_SM_MUTED"))
        top.addStretch(1)
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setFlat(True)
        _icon_utils.set_button_icon(self.edit_btn, "expand")
        _theme.style(self.edit_btn, "LINK_BTN_SM")
        self.edit_btn.setToolTip(f'Open the rule editor for "{self.term}"')
        top.addWidget(self.edit_btn)
        find = _icon_utils.icon_button("search", f'Show every channel for "{self.term}" in Search', px=14)
        find.clicked.connect(lambda: self.searchRequested.emit(self.term))
        top.addWidget(find)
        remove = _icon_utils.icon_button("close", f'Stop watching for "{self.term}"', style="CLOSE_BTN", px=13)
        remove.clicked.connect(lambda: self.removeRequested.emit(self.term))
        top.addWidget(remove)
        self._layout.addLayout(top)

        self.title = _name(self.shows[0].title if self.one_show else self.term, bright=True)
        _theme.style(self.title, "GAME_CARD_TITLE")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout.addWidget(self.title)
        #: Where the view hangs the rule editor (``attach_rule_editor``).
        self.editor_slot = QVBoxLayout()
        self._layout.addLayout(self.editor_slot)

        listed = self.shows if MORE_SHOWS in self._opened else self.shows[:SHOWS_LISTED]
        for show in listed:
            self._add_show(show)
        if len(self.shows) > SHOWS_LISTED:
            n, is_open = len(self.shows) - SHOWS_LISTED, MORE_SHOWS in self._opened
            more = QPushButton(f"{n} fewer" if is_open else f"{n} more show{'' if n == 1 else 's'}")
            more.setFlat(True)
            _theme.style(more, "LINK_BTN_SM")
            _icon_utils.set_button_icon(more, "collapse" if is_open else "expand")
            more.setToolTip(f'{"Collapse" if is_open else "Expand"} the other shows "{self.term}" finds')
            more.clicked.connect(lambda: self.openChanged.emit(MORE_SHOWS, not is_open))
            self._layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
        self._layout.addStretch(1)

    def _time_left(self, airing: Airing) -> QLabel:
        label = _label(remaining_str(airing.stop, self._now), "TEXT_SM_MUTED")
        self._left.append((label, airing))
        return label

    def _add_show(self, show: WatchedShow) -> None:
        airing, live = show.first, show.on_now is not None
        if not self.one_show:
            head = QHBoxLayout()
            head.setSpacing(6)
            head.addWidget(_label("Now" if live else when_text(airing.start),
                                  "GAME_LIVE_TAG" if live else "TEXT_SM_MUTED"))
            name = _name(show.title, bright=live)
            head.addWidget(name, 1)
            if live:
                head.addWidget(self._time_left(airing))
            self._layout.addSpacing(2)
            self._layout.addLayout(head)
        if live:
            bar = ProgressBar(elapsed_pct(airing.start, airing.stop, self._now), height=6 if self.one_show else 3)
            self._bars.append((bar, airing))
            self._layout.addWidget(bar)
        self._layout.addWidget(self._line(show, airing, live))
        if show.key in self._opened and airing.others:
            self._layout.addWidget(self._channels(airing, live))
        coming = show.later if live else show.later[1:]
        if self.one_show and coming:
            n = len(coming[0].channels)
            self._layout.addWidget(_label(
                f"Next {when_text(coming[0].start)} · {n} channel{'' if n == 1 else 's'}", "TEXT_SM_MUTED"))

    def _line(self, show: WatchedShow, airing: Airing, live: bool) -> PlayLine:
        """The channel the show would play on, and how many others have it."""
        channel = airing.best
        line = PlayLine(True)
        line.channel = channel
        line.setToolTip(f"Click to {'play' if live else 'see its details'}\n{channel.name or channel.title}")
        line.clicked.connect(lambda c=channel, on=live: self.chose(c, on))
        line.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        line.customContextMenuRequested.connect(
            lambda pos, w=line, a=airing, c=channel: self.open_menu(a, c, w.mapToGlobal(pos)))
        row = QHBoxLayout(line)
        row.setContentsMargins(4, 2, 4, 2)
        row.setSpacing(5)
        if live:
            mark = QLabel()
            _theme.style(mark, "GAME_LIVE_TAG")
            _icon_utils.set_label_icon(mark, "play", 12)
            row.addWidget(mark)
        if channel.region:
            row.addWidget(make_region_chip(channel.region))
        row.addWidget(_name(channel.title, bright=live), 1)
        for chip in (_measured(channel), fps_chip(channel.fps) if channel.fps else None):
            if chip is not None:
                row.addWidget(chip)
        if airing.others:
            is_open = show.key in self._opened
            more = make_chip(f"+{airing.others}", selected=is_open)
            _icon_utils.set_button_icon(more, "live")
            more.setToolTip(f"{'Collapse' if is_open else 'Show'} the {airing.others} other "
                            f"channel{'' if airing.others == 1 else 's'} showing this")
            more.clicked.connect(lambda _=False, k=show.key, on=is_open: self.openChanged.emit(k, not on))
            row.addWidget(more)
            line.more_chip = more
        self.lines.append(line)
        return line

    def _channels(self, airing: Airing, live: bool) -> QWidget:
        host = QWidget()
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(1)
        slots = chip_slots(SimpleNamespace(language="", region=c.region, from_guide=False, tier=c.quality,
                                           verified=c.verified, fps=c.fps) for c in airing.channels)
        mine = self._preferred.get(airing.key, "")
        for channel in airing.channels:
            row = WatchChannelRow(self, airing, channel, preferred=channel.id == mine, live=live, slots=slots)
            column.addWidget(row)
            self.channel_rows.append(row)
        return host

    # ── what happens to it ─────────────────────────────────────────────────

    def sync_width(self, *, editing: bool = False) -> None:
        """Two cards wide while a list or the rule editor is open, else one."""
        wide = editing or bool(self.channel_rows)
        self.setFixedWidth(OPEN_WIDTH if wide else CARD_WIDTH)

    def tick(self, now: datetime) -> None:
        """Move the progress and the time left along."""
        for bar, airing in self._bars:
            bar.set_pct(elapsed_pct(airing.start, airing.stop, now))
        for label, airing in self._left:
            label.setText(remaining_str(airing.stop, now))

    def chose(self, channel: GuideChannel, live: bool) -> None:
        (self.playRequested if live else self.picked).emit(channel.id)

    def open_menu(self, airing: Airing, channel: GuideChannel, pos: QPoint) -> None:
        self.menuRequested.emit(GuideRow(CHANNEL, (airing.key, channel.id), airing=airing, channel=channel), pos)
