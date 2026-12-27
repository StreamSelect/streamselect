"""Channels, each with what is on now and in the next few hours, on one clock.

Painted, not built from widgets: a dozen channels by six hours is a hundred boxes, and
the now line has to cross all of them. What the pointer is over is asked of the same
rectangles the paint uses (:meth:`GuideTimeline.block_rect`).

Half an hour is always wide enough to read a title in, so the hours can be wider than the
room there is: ``GuideTimeline.bar`` scrolls them sideways, past names that stay put.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import NamedTuple, Optional

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QScrollArea, QScrollBar, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from streamselect.core.epg_utils import fmt_time, now_utc, remaining_str, to_local, when_text
from streamselect.core.guide_cuts import cuts_around
from streamselect.core.guide_shows import EXACT, IN_ABOUT, IN_TITLE, GuideChannel, match_of, said_where
from streamselect.gui import cursor_affordance, icons
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.channel_list_delegate import ChannelRowDelegate
from streamselect.gui.channel_list_section_band import CARET_OPEN, CARET_SHUT
from streamselect.gui.channel_row_cells import _quality_cell
from streamselect.gui.guide_rows import on_gold, paint_marks
from streamselect.gui.token_color import to_qcolor

CLOCK_H, HEADING_H, ROW_H = 26, 28, 40
NAME_W = 290
BUTTON_W, BUTTON_ICON = 22, 14
CHIP_HEIGHT = 18
_BLOCK_GAP, _TEXT_PAD, _RADIUS = 2, 6, 5
#: Characters of a title that fit on one of its two lines in a half-hour box.
_HALF_HOUR_CHARS = 16
#: A programme narrower than this has no box: only the sliver at either edge gets here.
_NARROWEST = 4
#: The break shown where hours without a match are left out.
_CUT_W = 26
#: Characters of a description a tooltip quotes.
_TIP_CHARS = 90

#: Why a channel has no programmes: (what its row says, what to do about it).
NO_GUIDE = {
    "reading": ("Reading…", ""),
    "ok": ("No listings", "Its source's guide has nothing for this channel in these hours"),
    "source_off": ("Its source is turned off", "Turn the source back on in Sources, or remove the channel"),
    "gone": ("This channel no longer exists", "Its source was removed. Pin the same channel from another source"),
}


class Block(NamedTuple):
    """One programme on a row, cut where the next one starts."""

    title: str
    start: datetime
    stop: datetime
    wanted: bool = False
    about: str = ""

    def says(self, words: str) -> bool:
        """Whether a search for *words* found this programme."""
        return self.match(words) > 0

    def match(self, words: str) -> int:
        return match_of(self.title, self.about, words)


@dataclass(frozen=True)
class TimelineRow:
    channel: GuideChannel
    blocks: tuple[Block, ...] = ()
    state: str = "ok"
    pinned: bool = False
    note: str = ""                        # a second line for the name's tooltip
    named: bool = False                   # a search found the channel itself, so all it shows counts


@dataclass(frozen=True)
class TimelineGroup:
    label: str
    rows: tuple[TimelineRow, ...]
    tip: str = ""                         # the heading's tooltip
    name: str = ""                        # what groupToggled calls it
    shut: bool = False                    # collapsed: its heading alone


def blocks_of(programmes, wanted) -> tuple[Block, ...]:
    """*programmes* (by start time) as boxes that never overlap: a guide's own end time
    can run past the next start, and the next show is the truer of the two."""
    out: list[Block] = []
    for p in programmes:
        if out and p.start_time < out[-1].stop:
            if p.start_time <= out[-1].start:
                continue
            out[-1] = out[-1]._replace(stop=p.start_time)
        out.append(Block(p.title or "", p.start_time, p.stop_time, bool(wanted(p)),
                         getattr(p, "description", None) or ""))
    return tuple(out)


def two_lines(text: str, fm: QFontMetrics, room: int) -> list[str]:
    """*text* on one line if it fits *room*, else broken between words onto two, the
    second cut short when even that is not enough."""
    if fm.horizontalAdvance(text) <= room:
        return [text]
    words, first = text.split(), ""
    while words and fm.horizontalAdvance(f"{first} {words[0]}".strip()) <= room:
        first = f"{first} {words.pop(0)}".strip()
    if not first or not words:                 # one long word: nowhere to break it
        return [fm.elidedText(text, Qt.TextElideMode.ElideRight, room)]
    return [first, fm.elidedText(" ".join(words), Qt.TextElideMode.ElideRight, room)]


class GuideTimeline(QWidget):
    """See the module docstring. A row is a channel; a box is a programme on it."""

    picked = pyqtSignal(str)                          # channel id
    played = pyqtSignal(str)                          # channel id
    pinToggled = pyqtSignal(str, bool)                # channel id, pin it
    removeRequested = pyqtSignal(str)                 # channel id
    groupToggled = pyqtSignal(str, bool)              # group name, collapse it
    readWanted = pyqtSignal(list)                     # ids of channels in view whose state is "reading"
    menuRequested = pyqtSignal(object, object, QPoint)  # TimelineRow, Block or None, where

    def __init__(self, back: timedelta, ahead: timedelta, parent=None, *, clock=now_utc, removable=True,
                 name="My Channels"):
        super().__init__(parent)
        self._back, self._ahead, self._clock = back, ahead, clock
        self.groups: list[TimelineGroup] = []
        self.cuts: tuple = ()                         # (start, stop) of the hours left out
        self.words = ""                               # what was searched for
        #: (top, row) per channel and (top, group) per heading, filled by set_groups.
        self.placed: list[tuple[int, TimelineRow]] = []
        self.headings: list[tuple[int, TimelineGroup]] = []
        self.current: Optional[str] = None
        self._over: Optional[int] = None
        self._over_group = ""                         # the heading the pointer is on
        self._cells = ChannelRowDelegate(self)        # the search list's fonts and chips
        #: Scrolls the hours; whoever hosts the timeline places it. Hidden when all fit.
        self.bar = QScrollBar(Qt.Orientation.Horizontal, self)
        self.bar.setToolTip("Scroll to later programmes")
        self.bar.setAccessibleName("Scroll to later programmes")
        self.bar.valueChanged.connect(self.update)
        self._fit_bar()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(name)
        self._removable = removable                   # whether rows carry a remove button
        self._asked: set[str] = set()                 # painted without their programmes, to be read

    def set_groups(self, groups: list[TimelineGroup], words: str = "", times: Optional[list] = None) -> None:
        """Show *groups*, with what a search for *words* found marked. *times* is when the
        matches are: the hours without any are left out."""
        self.words = words
        self.cuts = cuts_around(times, *self.span()) if times and groups else ()
        self._fit_bar()
        self.groups = [g for g in groups if g.rows]
        self.placed, self.headings, y = [], [], CLOCK_H
        for group in self.groups:
            self.headings.append((y, group))
            y += HEADING_H
            for row in () if group.shut else group.rows:
                self.placed.append((y, row))
                y += ROW_H
        self._over = None
        self.setFixedHeight(y)
        self.update()

    def fill(self, blocks: dict[str, tuple[Block, ...]]) -> None:
        """The programmes of channels that were still "reading"."""
        self.placed = [(top, replace(row, blocks=blocks[row.channel.id], state="ok") if row.channel.id in blocks else row)
                       for top, row in self.placed]
        self.update()

    def set_ahead(self, ahead: timedelta) -> None:
        self._ahead = ahead
        self._fit_bar()
        self.update()

    def show_from(self, t: datetime) -> None:
        """Scroll the hours so *t* is the first in view."""
        self.bar.setValue(self.x_of(t) + self.bar.value() - NAME_W)

    def scroller(self) -> QScrollArea:
        """The page the channels scroll in; the hours stay at its top. The host also
        places :attr:`bar`, below it."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 8)
        column.addWidget(self)
        column.addStretch(1)
        area.setWidget(body)
        area.verticalScrollBar().valueChanged.connect(self.update)      # the hours move with it
        return area

    def group_at_top(self) -> str:
        """The name of the group whose channels are at the top of what is in view."""
        top = self.visibleRegion().boundingRect().top() + CLOCK_H
        return next((g.name for y, g in reversed(self.headings) if y <= top), "")

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(NAME_W + 400, self.height())

    # ── geometry ───────────────────────────────────────────────────────────

    def span(self) -> tuple[datetime, datetime]:
        now = self._clock()
        return now - self._back, now + self._ahead

    def x_of(self, t: datetime) -> int:
        first, last = self.span()
        t = max(first, min(last, t))
        passed = [(start, stop) for start, stop in self.cuts if start < t]
        breaks = _CUT_W * sum(stop <= t for _start, stop in passed)
        shown = t - first - self._left_out(passed, first, t)
        whole = last - first - self._left_out(self.cuts, first, last)
        return NAME_W + breaks + round(shown / whole * (self._hours_width() - _CUT_W * len(self.cuts))) - self.bar.value()

    @staticmethod
    def _left_out(cuts, first: datetime, last: datetime) -> timedelta:
        return sum((max(timedelta(), min(stop, last) - max(start, first)) for start, stop in cuts), timedelta())

    def _hours_width(self) -> int:
        """How wide every hour together is: the room there is, or more to keep titles readable."""
        fm = QFontMetrics(self._cells._meta_font(self.font()))
        half_hour = fm.averageCharWidth() * _HALF_HOUR_CHARS + 2 * _TEXT_PAD + _BLOCK_GAP
        if self.cuts:                             # to scale, however little is left
            kept = self._back + self._ahead - self._left_out(self.cuts, *self.span())
            return round(half_hour * (kept / timedelta(minutes=30))) + _CUT_W * len(self.cuts)
        halves = (self._back + self._ahead) / timedelta(minutes=30)
        return max(self.width() - NAME_W, round(half_hour * halves))

    def _fit_bar(self) -> None:
        room = max(1, self.width() - NAME_W)
        self.bar.setRange(0, max(0, self._hours_width() - room) if self.width() > NAME_W else 0)
        self.bar.setPageStep(room)
        self.bar.setSingleStep(max(1, room // 8))
        self.bar.setVisible(self.bar.maximum() > 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._fit_bar()

    def block_rect(self, top: int, block: Block) -> QRect:
        # Cut at the names, so a title scrolled partly under them still starts in view.
        left, right = max(NAME_W, self.x_of(block.start)), self.x_of(block.stop)
        return QRect(left + _BLOCK_GAP // 2, top, max(0, right - left - _BLOCK_GAP), ROW_H - 5)

    def cut_rects(self) -> list[tuple[QRect, datetime, datetime]]:
        """The breaks in view, each with the time it leaves out. The end of the guide is
        left out without one."""
        last = self.span()[1]
        return [(QRect(x, 0, _CUT_W, self.height()), start, stop) for start, stop in self.cuts
                if stop < last and (x := self.x_of(stop) - _CUT_W) + _CUT_W > NAME_W and x < self.width()]

    def button_rects(self, top: int) -> tuple[QRect, QRect]:
        """Where a row's pin and remove buttons are, on the row you point at."""
        y = top + (ROW_H - 5 - BUTTON_W) // 2
        last = QRect(NAME_W - BUTTON_W - 6, y, BUTTON_W, BUTTON_W)
        return (last.translated(-BUTTON_W, 0), last) if self._removable else (last, QRect())

    @staticmethod
    def heading_rect(top: int) -> QRect:
        return QRect(6, top, NAME_W - 14, HEADING_H - 4)

    def _group_at(self, pos: QPoint) -> Optional[TimelineGroup]:
        """The group whose heading is under *pos*."""
        return next((group for top, group in self.headings
                     if top <= pos.y() < top + HEADING_H and pos.x() < NAME_W), None)

    def _at(self, pos: QPoint) -> tuple[Optional[int], str, Optional[Block]]:
        """(row number, part, programme) under *pos*; part is "pin", "remove", "name",
        "block" or ""."""
        for i, (top, row) in enumerate(self.placed):
            if not top <= pos.y() < top + ROW_H:
                continue
            pin, remove = self.button_rects(top)
            if pin.contains(pos):
                return i, "pin", None
            if remove.contains(pos):
                return i, "remove", None
            if pos.x() < NAME_W:
                return i, "name", None
            if any(area.contains(pos) for area, _start, _stop in self.cut_rects()):
                return i, "", None
            block = next((b for b in row.blocks if self.block_rect(top, b).contains(pos)), None)
            return i, "block" if block else "", block
        return None, "", None

    # ── painting ───────────────────────────────────────────────────────────

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._small, self._bold = self._cells._meta_font(self.font()), self._cells._title_font(self.font())
        sky = self.visibleRegion().boundingRect().top()      # the hours stay in view
        self._paint_lines(painter)
        painter.setFont(self._small)
        for top, group in self.headings:
            self._paint_heading(painter, top, group)
        now = self._clock()
        for i, (top, row) in enumerate(self.placed):
            if event.rect().intersects(QRect(0, top, self.width(), ROW_H)):
                self._paint_row(painter, i, top, row, now)
                if row.state == "reading":
                    self._ask(row.channel.id)
        self._paint_cuts(painter)
        if sky > 0:
            painter.fillRect(QRect(0, sky, self.width(), CLOCK_H), self.palette().window())
        self._paint_clock(painter, sky)
        x = self.x_of(now)
        if self.placed and x >= NAME_W and not any(start <= now < stop for start, stop in self.cuts):
            painter.setPen(QPen(to_qcolor(_theme.COLOR_OK), 2))
            painter.drawLine(x, sky + CLOCK_H - 6, x, self.height())
        painter.end()

    def _ask(self, channel_id: str) -> None:
        """Have it read once this paint is over, together with the rest in view."""
        if not self._asked:
            QTimer.singleShot(0, self._tell_asked)
        self._asked.add(channel_id)

    def _tell_asked(self) -> None:
        asked, self._asked = sorted(self._asked), set()
        self.readWanted.emit(asked)

    def _paint_heading(self, painter, top: int, group: TimelineGroup) -> None:
        """The group's name, and at the end of the names column how many it has and
        which way it goes."""
        area, bottom = self.heading_rect(top), Qt.AlignmentFlag.AlignBottom
        lit = group.name and group.name == self._over_group
        painter.setPen(to_qcolor(_theme.COLOR_TEXT_HI if lit else _theme.COLOR_MUTED))
        painter.drawText(area, bottom | Qt.AlignmentFlag.AlignLeft, group.label)
        painter.drawText(area, bottom | Qt.AlignmentFlag.AlignRight,
                         f"{len(group.rows)}  {CARET_SHUT if group.shut else CARET_OPEN}")

    def _hours(self):
        """``(x, time)`` of each full hour in view."""
        first, last = self.span()
        local = to_local(first)
        t = first + timedelta(minutes=60 - local.minute, seconds=-local.second, microseconds=-local.microsecond)
        while t < last:
            if NAME_W <= (x := self.x_of(t)) <= self.width() and not any(a <= t < b for a, b in self.cuts):
                yield x, t
            t += timedelta(hours=1)

    def _paint_lines(self, painter) -> None:
        """A hairline down the page at each hour."""
        painter.setPen(to_qcolor(_theme.COLOR_LINE))
        for x, _t in self._hours():
            painter.drawLine(x, 4, x, self.height())

    def _paint_clock(self, painter, y: int) -> None:
        """The hours along the top of what is in view."""
        fm = QFontMetrics(self._small)
        breaks = self.cut_rects()
        # Where the guide goes on after a break, with its day; then each hour there is room for.
        marks = [(area.right() + 1, when_text(stop)) for area, _start, stop in breaks]
        taken = [(x, x + 12 + fm.horizontalAdvance(text)) for x, text in marks] + [
            (area.left(), area.right()) for area, _start, _stop in breaks]
        for x, t in self._hours():
            text = fmt_time(t)
            end = x + 12 + fm.horizontalAdvance(text)
            if not any(x < stop and end > start for start, stop in taken):
                marks.append((x, text))
        for x, text in marks:
            if x + 6 + fm.horizontalAdvance(text) <= self.width():
                painter.setFont(self._small)
                painter.setPen(to_qcolor(_theme.COLOR_MUTED))
                painter.drawText(QRect(x + 5, y, 140, CLOCK_H - 4),
                                 Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def _paint_cuts(self, painter) -> None:
        """Each break: a gap down the page with a dashed line in it."""
        for area, _start, _stop in self.cut_rects():
            painter.fillRect(area.intersected(QRect(NAME_W, 0, self.width(), self.height())), self.palette().window())
            if (x := area.center().x()) > NAME_W:
                painter.setPen(QPen(to_qcolor(_theme.COLOR_MUTED_2), 1, Qt.PenStyle.DashLine))
                painter.drawLine(x, CLOCK_H, x, self.height())

    def _paint_row(self, painter, i: int, top: int, row: TimelineRow, now: datetime) -> None:
        pointed = i == self._over or (self.hasFocus() and row.channel.id == self.current)
        height = ROW_H - 5
        if pointed or row.channel.id == self.current:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(to_qcolor(_theme.COLOR_ROW_SELECTED_FILL if row.channel.id == self.current
                                       else _theme.COLOR_ROW_HOVER_FILL))
            painter.drawRoundedRect(QRect(0, top, NAME_W - 4, height), _RADIUS, _RADIUS)
        self._paint_name(painter, top, row, pointed)
        fm = QFontMetrics(self._small)
        for block in row.blocks:
            box = self.block_rect(top, block)
            if box.width() < _NARROWEST:
                continue
            on = block.start <= now < block.stop
            found = block.match(self.words)
            if self.words and not (found or row.named):   # its place in time, and no more
                painter.setPen(to_qcolor(_theme.COLOR_LINE))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(box, _RADIUS, _RADIUS)
                continue
            # Solid gold: the show searched for. A tint: its title says the words. An outline: its description does.
            painter.setPen(to_qcolor(_theme.COLOR_OK if block.wanted else
                                     _theme.COLOR_GOLD if found == IN_ABOUT else
                                     _theme.COLOR_ACCENT if on else _theme.COLOR_LINE))
            painter.setBrush(to_qcolor(_theme.COLOR_BG_SECTION))
            painter.drawRoundedRect(box, _RADIUS, _RADIUS)
            if found >= IN_TITLE:
                painter.setBrush(to_qcolor(_theme.COLOR_GOLD if found == EXACT else _theme.OVERLAY_GOLD_28))
                painter.drawRoundedRect(box, _RADIUS, _RADIUS)
            room = box.width() - 2 * _TEXT_PAD
            if room > fm.horizontalAdvance("…"):
                lines = two_lines(block.title, fm, room)
                ink = (on_gold() if found == EXACT else
                       _theme.COLOR_TEXT_HI if on or found else _theme.COLOR_TEXT)
                y = box.top() + (box.height() - fm.height() * len(lines)) // 2
                for n, line in enumerate(lines):
                    self._cells._draw_text(painter, QRect(box.left() + _TEXT_PAD, y + n * fm.height(), room, fm.height()),
                                           line, ink, self._small)
        if not row.blocks:
            left = max(NAME_W, self.x_of(now)) + _TEXT_PAD          # past the now line, not under it
            self._cells._draw_text(painter, QRect(left, top, self.width() - left, height),
                                   NO_GUIDE[row.state][0],
                                   _theme.COLOR_MUTED if row.state == "ok" else _theme.COLOR_WARN, self._small)

    def _paint_name(self, painter, top: int, row: TimelineRow, pointed: bool) -> None:
        """The channel: where from, its name, its quality; its buttons when pointed at."""
        height = ROW_H - 5
        channel, fm = row.channel, QFontMetrics(self._small)
        pin, remove = self.button_rects(top)
        x, right = 8, (pin.left() if pointed or row.pinned else NAME_W - 8) - 4
        if channel.region:
            width = fm.horizontalAdvance(channel.region)
            self._cells._draw_text(painter, QRect(x, top, width, height), channel.region,
                                   _theme.COLOR_MUTED, self._small)
            x += width + 7
        cell = _quality_cell(channel.quality)
        if cell is not None and channel.verified:
            cell = cell._replace(text=f"{cell.text} {icons.verified_icon}")
        chip_w = self._cells._cell_width(fm, cell) if cell is not None else 0
        bold = QFontMetrics(self._bold)
        room = max(0, right - x - (chip_w + 7 if chip_w else 0))
        name = bold.elidedText(channel.title, Qt.TextElideMode.ElideRight, room)
        paint_marks(painter, QRect(x, top, room, height), name, self._bold, self.words)
        self._cells._draw_text(painter, QRect(x, top, room, height), name, _theme.COLOR_ROW_TITLE, self._bold)
        if chip_w:
            self._cells._paint_cell(painter, QRect(x + bold.horizontalAdvance(name) + 7,
                                                   top + (height - CHIP_HEIGHT) // 2, chip_w, CHIP_HEIGHT),
                                    cell, self._small)
        for area, role, shown, lit in ((pin, "pin", pointed or row.pinned, row.pinned),
                                       (remove, "close", pointed and self._removable, False)):
            pixmap = _icon_utils.role_pixmap(role, _theme.COLOR_ACCENT if lit else _theme.COLOR_ROW_META,
                                             BUTTON_ICON)
            if shown and not pixmap.isNull():
                painter.drawPixmap(QRect(area.center().x() - BUTTON_ICON // 2, area.center().y() - BUTTON_ICON // 2,
                                         BUTTON_ICON, BUTTON_ICON), pixmap)

    # ── pointer and keyboard ───────────────────────────────────────────────

    def _pick(self, i: int) -> None:
        self.current = self.placed[i][1].channel.id
        self.update()
        self.picked.emit(self.current)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        pos = event.position().toPoint()
        i, part, _block = self._at(pos)
        group = self._group_at(pos)
        if group is not None and event.button() == Qt.MouseButton.LeftButton:
            return self.groupToggled.emit(group.name, not group.shut)
        if i is None or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        row = self.placed[i][1]
        if part == "pin":
            self.pinToggled.emit(row.channel.id, not row.pinned)
        elif part == "remove":
            self.removeRequested.emit(row.channel.id)
        else:
            self._pick(i)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt API)
        i, part, _block = self._at(event.position().toPoint())
        if i is not None and part not in ("pin", "remove") and event.button() == Qt.MouseButton.LeftButton:
            self.played.emit(self.placed[i][1].channel.id)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        pos = event.position().toPoint()
        i, _part, _block = self._at(pos)
        group = self._group_at(pos)
        over = group.name if group else ""
        cursor_affordance.set_clickable(self, i is not None or group is not None)
        if (i, over) != (self._over, self._over_group):
            self._over, self._over_group = i, over
            self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Sideways, or with Shift held, moves along the hours; else the page scrolls."""
        delta = event.angleDelta()
        shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        along = delta.x() if abs(delta.x()) > abs(delta.y()) else delta.y() if shift else 0
        if along and self.bar.maximum():
            self.bar.setValue(self.bar.value() - round(along / 120 * self.bar.singleStep()))
            event.accept()
        else:
            super().wheelEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._over, self._over_group = None, ""
        self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        i, _part, block = self._at(event.pos())
        if i is not None:
            self.menuRequested.emit(self.placed[i][1], block, event.globalPos())

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        ids = [row.channel.id for _top, row in self.placed]
        at = ids.index(self.current) if self.current in ids else -1
        key = event.key()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and ids:
            step = at + (1 if key == Qt.Key.Key_Down else -1)
            if 0 <= step < len(ids):
                return self._pick(step)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and self.bar.maximum():
            step = self.bar.singleStep()
            return self.bar.setValue(self.bar.value() + (step if key == Qt.Key.Key_Right else -step))
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and at >= 0:
            return self.played.emit(self.current)
        elif key == Qt.Key.Key_Delete and at >= 0 and self._removable:
            return self.removeRequested.emit(self.current)
        super().keyPressEvent(event)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            text = self.tip(event.pos())
            QToolTip.showText(event.globalPos(), text, self) if text else QToolTip.hideText()
            return True
        return super().event(event)

    def tip(self, pos: QPoint) -> str:
        """What the pointer is over, in words."""
        for area, start, stop in self.cut_rects():
            if area.contains(pos) and pos.x() >= NAME_W:
                return f"No matches from {when_text(start)} to {when_text(stop)}"
        i, part, block = self._at(pos)
        if i is None:
            group = self._group_at(pos)
            if group is None:
                return ""
            does = f"{'Expand' if group.shut else 'Collapse'} {group.label}"
            return f"{group.tip}\n{does}" if group.tip else does
        row = self.placed[i][1]
        if part == "pin":
            return "Unpin this channel" if row.pinned else "Pin this channel, so it always stays here"
        if part == "remove":
            return "Remove this channel from the list"
        if block is not None:
            now = self._clock()
            left = f" · {remaining_str(block.stop, now)}" if block.start <= now else ""
            why = textwrap.shorten(said_where(block.title, block.about, self.words), _TIP_CHARS, placeholder="…")
            why = f"“{why}”\n" if why else ""
            return f"{block.title}\n{fmt_time(block.start)}–{fmt_time(block.stop)}{left}\n{why}Double-click to play"
        if part != "name":
            return NO_GUIDE[row.state][1] if not row.blocks else ""
        lines = [row.channel.name or row.channel.title, row.channel.quality_tip, row.note,
                 NO_GUIDE[row.state][1] if row.state != "ok" else "", "Double-click to play"]
        return "\n".join(line for line in lines if line)
