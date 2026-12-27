"""What's On's list: the search list's look, one row per show.

A country is a section band, a show is one row (how far in it is, its name, the channel
it would play on, what that channel really shows), and "+7 channels" opens the others
underneath. Row height follows the size chosen for the search list, because the rows
come from the same delegate.

Three parts, and only the last knows Qt views: :func:`build_rows` decides which lines
there are, :class:`GuideRowsModel` holds them, :class:`GuideRowDelegate` draws them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, NamedTuple, Optional

from PyQt6.QtCore import QAbstractListModel, QModelIndex, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QStyle, QStyleOptionViewItem

from streamselect.core.epg_utils import fmt_time, now_utc, remaining_str
from streamselect.core.guide_shows import EXACT, Airing, Country, GuideChannel, match_of, places, said_where, says
from streamselect.gui import channel_row_layout as _layout
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import icons as _icons
from streamselect.gui import theme as _theme
from streamselect.gui.channel_list_delegate import ChannelRowDelegate
from streamselect.gui.channel_list_roles import (
    PLOT_ROLE,
    ROW_KIND_ROLE,
    SECTION_COLLAPSED_ROLE,
    SECTION_COUNT_ROLE,
    SECTION_LABEL_ROLE,
    TITLE_ROLE,
)
from streamselect.gui.channel_list_section_band import CARET_OPEN, CARET_SHUT
from streamselect.gui.channel_row_cells import _Cell, _quality_cell
from streamselect.gui.progress_paint import elapsed_pct, paint_progress
from streamselect.gui.token_color import to_qcolor
from streamselect.gui.recording_indicators import indicator_for, vector_key_for

HEADER, SHOW, CHANNEL, NAMELESS, END = "header", "show", "feed", "nameless", "end"
#: The END row that goes on to what is on later: the one that can be clicked.
GO_LATER = (END, "later")

#: The :class:`GuideRow` behind an index.
ROW_ROLE = int(Qt.ItemDataRole.UserRole) + 200

# The row's columns, in px. Held on every row, so nothing moves from row to row or when
# the pointer arrives.
BAR_W, BAR_H = 58, 4
QUALITY_W, FPS_W = 60, 62
BUTTON_W, BUTTON_ICON = 24, 15
EDGE, GAP = 10, 12
INDENT = BAR_W + GAP
#: After the name of a channel whose listings may be another station's.
LESS_SURE = "  ·  LESS SURE"


@dataclass(frozen=True)
class GuideRow:
    """One line of the list. ``key`` names it across reloads."""

    kind: str
    key: tuple
    label: str = ""
    count: int = 0
    shut: bool = False
    airing: Optional[Airing] = None
    channel: Optional[GuideChannel] = None
    preferred: bool = False
    hidden: tuple[str, ...] = ()          # why, when you hid it (core/guide_hidden)
    words: str = ""                       # what was searched for
    said: str = ""                        # where the description says it, when the title does not
    region: str = ""                      # the region's name, when that is what was found

    @property
    def clickable(self) -> bool:
        """Whether the whole line is a button."""
        return self.kind in (HEADER, NAMELESS) or self.key == GO_LATER

    @property
    def channel_id(self) -> str:
        return self.channel.id if self.channel else ""

    @property
    def title(self) -> str:
        return self.airing.title if self.airing else ""

    @property
    def start(self) -> Optional[datetime]:
        return self.airing.times[self.channel.id][0] if self.channel else None

    @property
    def stop(self) -> Optional[datetime]:
        return self.airing.times[self.channel.id][1] if self.channel else None


def build_rows(countries: Iterable[Country], names: dict, *, shut: set, opened: set, preferred: dict,
               everything_open: bool = False, words: str = "",
               region_of: Callable[[str], str] = lambda channel_id: "",
               why: Callable[[str, str], tuple[str, ...]] = lambda title, channel_id: ()) -> list[GuideRow]:
    """The lines to show.

    *names* is country code -> its heading. *shut* holds the codes of collapsed
    countries, *opened* the ``(code, show)`` keys whose channels are listed and
    ``(code,)`` for a country whose nameless listings are. *everything_open* (while
    searching) shows a match even in a collapsed country. *why* gives a hidden show's
    reasons, from its title and channel id. *words* is what was searched for, and
    *region_of* names a channel's region.
    """
    rows: list[GuideRow] = []

    def add(code: str, airing: Airing, hidden: bool = False) -> None:
        key = (code, airing.key, "hidden") if hidden else (code, airing.key)

        def reasons(channel: GuideChannel) -> tuple[str, ...]:
            return why(airing.title, channel.id) if hidden else ()
        is_open = key in opened and airing.others > 0
        mine, said = preferred.get(airing.key, ""), said_where(airing.title, airing.description, words)
        unsaid = bool(words) and not (said or says(airing.title, words) or says(airing.best.title, words))
        rows.append(GuideRow(SHOW, (SHOW, *key), count=airing.others, shut=not is_open, airing=airing,
                             channel=airing.best, preferred=airing.best.id == mine, hidden=reasons(airing.best),
                             words=words, said=said, region=region_of(airing.best.id) if unsaid else ""))
        if is_open:
            rows.extend(GuideRow(CHANNEL, (CHANNEL, *key, c.id), airing=airing, channel=c, words=words,
                                 preferred=c.id == mine, hidden=reasons(c)) for c in airing.channels)

    for country in countries:
        closed = country.code in shut and not everything_open
        rows.append(GuideRow(HEADER, (HEADER, country.code), label=names[country.code],
                             count=country.count, shut=closed))
        if closed:
            continue
        for airing in country.shows:
            add(country.code, airing)
        if country.nameless:
            channels = sum(len(a.channels) for a in country.nameless)
            closed = (country.code,) not in opened and not everything_open
            rows.append(GuideRow(
                NAMELESS, (NAMELESS, country.code), count=channels, shut=closed,
                label=f"{channels} channel{'' if channels == 1 else 's'} whose guide doesn't say what is on"))
            if not closed:
                for airing in country.nameless:
                    add(country.code, airing)
        for airing in country.hidden:
            add(country.code, airing, hidden=True)
    return rows


class GuideRowsModel(QAbstractListModel):
    """The rows, as the search list's delegate reads them."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.rows: list[GuideRow] = []
        #: ``RecordingManager.progress()``, for each row's record mark.
        self.recordings: list = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        if role == ROW_KIND_ROLE:
            return row.kind
        if role == ROW_ROLE:
            return row
        if row.kind == HEADER:
            return {SECTION_LABEL_ROLE: row.label, SECTION_COUNT_ROLE: row.count,
                    SECTION_COLLAPSED_ROLE: row.shut}.get(role)
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return row.label or f"{row.title}, {row.channel.title}"
        if role == TITLE_ROLE:
            return row.title
        if role == PLOT_ROLE and row.kind == SHOW:
            return row.said or row.airing.description
        return None

    def set_rows(self, rows: list[GuideRow]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class GuideBox(NamedTuple):
    """Where one row's parts go. ``fill`` and ``marker`` are the search list's own."""

    fill: QRect
    marker: QRect
    bar: QRect
    title: QRect
    meta: QRect
    more: QRect
    about: QRect
    record: QRect
    hide: QRect
    quality: QRect
    fps: QRect


class GuideRowDelegate(ChannelRowDelegate):
    """Draws a :class:`GuideRow`. ``can_record`` is off where recording is not offered."""

    can_record = True

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._heights: dict[tuple, int] = {}

    # ── geometry ───────────────────────────────────────────────────────────

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt API)
        """Rows of a kind are one height, and a day of the guide is 26,000 of them, all asked
        again whenever a page is added: worked out once per kind."""
        key = (index.data(ROW_KIND_ROLE), self._line_count(index), option.font.key())
        height = self._heights.get(key)
        if height is None:
            height = self._heights[key] = self._row_size(option, index).height()
        return QSize(option.rect.width(), height)

    def _row_size(self, option, index) -> QSize:
        if index.data(ROW_KIND_ROLE) in (CHANNEL, NAMELESS, END):
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            return QSize(option.rect.width(), _layout.row_height(
                QFontMetrics(self._title_font(opt.font)).height(), has_art=False))
        return super().sizeHint(option, index)

    def box(self, rect: QRect, index, base_font) -> GuideBox:
        """Every rect of one row, from its size and text alone. What the pointer is over
        is asked of this same layout, so what is drawn is what is clicked."""
        row: GuideRow = index.data(ROW_ROLE)
        frame = _layout.row_layout(rect, has_art=False, art_square=True, rail_w=0)
        inner = frame.fill
        title_fm = QFontMetrics(self._title_font(base_font))
        meta_fm = QFontMetrics(self._meta_font(base_font))
        mid = inner.center().y()

        def slot(right: int, width: int, height: int) -> QRect:
            return QRect(right - width, mid - height // 2, width, height)

        right = inner.right() - EDGE
        fps = slot(right, FPS_W, _layout.CHIP_H)
        quality = slot(fps.left(), QUALITY_W, _layout.CHIP_H)
        hide = slot(quality.left() - GAP, BUTTON_W, BUTTON_W)
        record = slot(hide.left(), BUTTON_W if self.can_record else 0, BUTTON_W)
        text_right = record.left() - GAP
        left = inner.left() + EDGE
        bar = QRect(left, mid - BAR_H // 2 + 1, BAR_W, BAR_H)
        x = left + INDENT
        width = max(0, text_right - x)
        about = more = QRect()
        more_w = meta_fm.horizontalAdvance(more_text(row)) if row.kind == SHOW and row.count else 0
        if row.kind != SHOW:
            bar = QRect()
            title, meta = QRect(x, rect.top(), width, rect.height()), QRect()
        elif self._line_count(index) == 1:
            split = width * 55 // 100
            title = QRect(x, rect.top(), max(0, split - GAP), rect.height())
            meta = QRect(x + split, rect.top(), width - split, rect.height())
        else:
            lines = self._line_count(index)
            height = title_fm.height() + (lines - 1) * (meta_fm.height() + _layout.LINE_GAP)
            y = rect.top() + (rect.height() - height) // 2
            title = QRect(x, y, width, title_fm.height())
            meta = QRect(x, title.bottom() + 1 + _layout.LINE_GAP, width, meta_fm.height())
            if lines > 2:
                about = QRect(x, meta.bottom() + 1 + _layout.LINE_GAP, width, meta_fm.height())
        if more_w:
            room = max(0, meta.width() - more_w - GAP)
            used = min(room, meta_fm.horizontalAdvance(self._meta_text(row, index)) + 2)   # rounding
            more = QRect(meta.left() + used + GAP, meta.top(), more_w, meta.height())
            meta.setWidth(used)
        return GuideBox(inner, frame.marker, bar, title, meta, more, about, record, hide, quality, fps)

    def part_at(self, rect: QRect, index, base_font, pos: QPoint) -> str:
        """What *pos* is on: ``"more"``, ``"hide"``, ``"record"``, ``"quality"``, ``"bar"`` or ""."""
        if index.data(ROW_KIND_ROLE) not in (SHOW, CHANNEL):
            return ""
        box = self.box(rect, index, base_font)
        for name in ("more", "hide", "record", "quality", "fps", "bar"):
            area = getattr(box, name)
            if not area.isEmpty() and area.adjusted(-2, -6, 2, 6).contains(pos):
                return "quality" if name == "fps" else name
        return ""

    def _meta_text(self, row: GuideRow, index) -> str:
        """The channel and the time, then what a search found where no line of its own shows it."""
        said = f"  ·  “{row.said}”" if row.said and self._line_count(index) < 3 else ""
        if row.region:
            said += f"  ·  {row.region}"
        return self._channel_and_time(row, index) + said

    def _channel_and_time(self, row: GuideRow, index) -> str:
        one_line = self._line_count(index) == 1
        when = self._when(row)
        name = row.channel.title + (LESS_SURE if row.channel.listed_as else "")
        return name if one_line and row.start <= now_utc() else f"{name}  ·  {when}"

    @staticmethod
    def _when(row: GuideRow) -> str:
        if row.start > now_utc():
            return f"{fmt_time(row.start)} to {fmt_time(row.stop)}"
        return remaining_str(row.stop)

    # ── painting ───────────────────────────────────────────────────────────

    def paint(self, painter, option, index) -> None:  # noqa: N802 (Qt API)
        row = index.data(ROW_ROLE)
        if row is None or row.kind == HEADER:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        box = self.box(option.rect, index, opt.font)
        title_font, meta_font = self._title_font(opt.font), self._meta_font(opt.font)
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setClipRect(option.rect)
        self._paint_chrome(painter, box, opt)
        if row.kind == END:
            self._draw_text(painter, box.title, row.label,
                            _theme.COLOR_ACCENT if row.clickable else _theme.COLOR_MUTED, meta_font)
            painter.restore()
            return
        if row.kind == NAMELESS:
            caret = CARET_SHUT if row.shut else CARET_OPEN
            self._elided(painter, box.title, f"{caret}  {row.label}", _theme.COLOR_MUTED, meta_font)
            painter.restore()
            return
        dim = _theme.COLOR_MUTED if row.hidden else None
        if row.kind == SHOW:
            if row.start <= now_utc():
                paint_progress(painter, box.bar, elapsed_pct(row.start, row.stop, now_utc()))
            self._elided(painter, box.title, row.title,
                         dim or (_theme.COLOR_OK if row.airing.wanted else _theme.COLOR_ROW_TITLE), title_font, row.words,
                         exact=match_of(row.title, "", row.words) == EXACT)
            self._elided(painter, box.meta, self._meta_text(row, index), dim or _theme.COLOR_ROW_META, meta_font,
                         row.words, but=self._when(row))
            if not box.more.isEmpty():
                self._draw_text(painter, box.more, more_text(row), _theme.COLOR_ACCENT, meta_font)
            if not box.about.isEmpty():
                self._elided(painter, box.about, row.said or row.airing.description, _theme.COLOR_MUTED, meta_font,
                             row.words)
        else:
            name = row.channel.title + ("  ·  PREFERRED" if row.preferred else "") + (
                LESS_SURE if row.channel.listed_as else "")
            self._elided(painter, box.title, name, dim or _theme.COLOR_ROW_META, meta_font, row.words)
        self._paint_quality(painter, box, row.channel, meta_font)
        pointed = bool(opt.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected))
        self._paint_buttons(painter, box, row, index, pointed)
        painter.restore()

    def _elided(self, painter, rect: QRect, text: str, colour, font, words: str = "", but: str = "",
                exact: bool = False) -> None:
        """*text*, cut to fit, with the *words* searched for marked wherever it says them
        except in *but* (the time, which no search looks at). *exact*: the text is what was searched for, so all of it
        is on solid gold."""
        fitted = QFontMetrics(font).elidedText(" ".join(text.split()) if "\n" in text else text,
                                               Qt.TextElideMode.ElideRight, rect.width())
        if exact:
            fm = QFontMetrics(font)
            painter.fillRect(QRect(rect.left(), rect.center().y() - fm.height() // 2,
                                   fm.horizontalAdvance(fitted), fm.height()), to_qcolor(_theme.COLOR_GOLD))
            colour = on_gold()
        else:
            paint_marks(painter, rect, fitted, font, words, but)
        self._draw_text(painter, rect, fitted, colour, font)

    def _paint_quality(self, painter, box: GuideBox, channel: GuideChannel, font) -> None:
        """The picture and the frame rate, each in its own column."""
        fm = QFontMetrics(font)
        for area, cell in ((box.quality, _quality_cell(channel.quality)),
                           (box.fps, _Cell(channel.fps, True, _theme.COLOR_MUTED, None, outline=True)
                            if channel.fps else None)):
            if cell is None:
                continue
            if channel.verified:
                cell = cell._replace(text=f"{cell.text} {_icons.verified_icon}")
            self._paint_cell(painter, QRect(area.left(), area.top(), self._cell_width(fm, cell), area.height()),
                             cell, font)

    def _paint_buttons(self, painter, box: GuideBox, row: GuideRow, index, pointed: bool) -> None:
        """Hide and record show on the row you point at; a recording, and the button that
        brings back what you hid, always show."""
        if self.can_record:
            state, _tip = indicator_for(row.channel_id, row.start, row.stop, index.model().recordings)
            if state or pointed:
                self._icon(painter, box.record, vector_key_for(state),
                           _theme.COLOR_ERR if state == "recording" else _theme.COLOR_ROW_META)
        if row.hidden:
            self._icon(painter, box.hide, "unhide", _theme.COLOR_ACCENT)
        elif pointed:
            self._icon(painter, box.hide, "hide", _theme.COLOR_ROW_META)

    @staticmethod
    def _icon(painter, area: QRect, role: str, colour: str) -> None:
        pixmap = _icon_utils.role_pixmap(role, colour, BUTTON_ICON)
        if not pixmap.isNull():
            painter.drawPixmap(QRect(area.center().x() - BUTTON_ICON // 2, area.center().y() - BUTTON_ICON // 2,
                                     BUTTON_ICON, BUTTON_ICON), pixmap)


def on_gold() -> str:
    """The colour of text on the solid gold an exact match is given."""
    return _theme.on_fill(to_qcolor(_theme.COLOR_GOLD).name())


def paint_marks(painter, rect: QRect, text: str, font, words: str, but: str = "") -> None:
    """A tint behind each place *text*, drawn from the left of *rect*, says the *words*
    searched for, except in *but*."""
    fm, low = QFontMetrics(font), text.casefold()
    if not words or len(low) != len(text):        # a letter that folds to two: places would be off
        return
    skip = range(text.index(but), text.index(but) + len(but)) if but and but in text else range(0)
    for at in places(text, words):
        if at not in skip:
            left, right = fm.horizontalAdvance(text[:at]), fm.horizontalAdvance(text[:at + len(words)])
            painter.fillRect(QRect(rect.left() + left, rect.center().y() - fm.height() // 2, right - left, fm.height()),
                             to_qcolor(_theme.OVERLAY_GOLD_28))


def more_text(row: GuideRow) -> str:
    """"+7 channels", and which way it goes."""
    return f"+{row.count} channel{'' if row.count == 1 else 's'} {CARET_SHUT if row.shut else CARET_OPEN}"
