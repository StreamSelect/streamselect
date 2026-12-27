"""Every game listed, of every sport, as boxes on one clock.

A game takes the first row that is free when it starts (``core/games/schedule``), so
there are no sections: each box says its own league. Hours are only as wide as the
games in them need to say who plays, so one can be wider than the next. A game that is on opens into its
card right under its row; one still to come has its alert bell. The boxes and hours are
painted (:class:`~streamselect.gui.hours_axis.HoursAxis`); bells, recording tags and the open card are
the list's own widgets, placed on them. ``sports_view_guide`` makes and places it.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QScrollBar, QSizePolicy, QToolTip, QWidget

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import fmt_time, local_weekday, to_local, when_text
from streamselect.core.games.schedule import in_rows, with_room
from streamselect.core.guide_cuts import HALF_HOUR, cuts_around
from streamselect.data.games_read import GameDTO
from streamselect.gui import cursor_affordance
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.channel_list_delegate import ChannelRowDelegate
from streamselect.gui.hours_axis import BLOCK_GAP, CLOCK_H, CUT_W, TEXT_PAD, HoursAxis
from streamselect.gui.token_color import to_qcolor

ROW_H = 46
_BOX_H = ROW_H - 5
_RADIUS, _ICON, _BELL_W = 5, 12, 26
#: An open card is at least this wide, or as wide as the guide.
_CARD_W = 620
_CARD_GAP = 5
#: With less of a box than this in view, its bell would cover its title.
_ROOM_FOR_BELL = 90
#: With less than this, nothing is written: it would be one letter and "…".
_ROOM_FOR_WORDS = 48
#: How wide half an hour is, in letters, where no game needs more.
_HALF_HOUR_LETTERS = 4


@dataclass(eq=False)
class GameBox:
    """One game on the guide."""

    game: GameDTO
    on: bool                              # on now: it opens; else it is still to come
    stop: datetime                        # when it is likely over
    alerted: bool = False
    bell: Optional[QWidget] = None        # its alert bell, while it is still to come
    tag: Optional[QWidget] = None         # its recording's tag

    @property
    def start(self) -> datetime:
        return self.game.start_utc

    @property
    def title(self) -> str:
        """The matchup, by nicknames in a league that has them."""
        first, joiner, second = self.game.sides
        first, second = (sports_catalog.short_team(self.game.sport, self.game.league, t) for t in (first, second))
        return f"{first} {joiner} {second}"


class _Clock(QWidget):
    """The hours, kept at the top of what is in view, over the bells and the open card."""

    def __init__(self, guide: "SportsGuide"):
        super().__init__(guide)
        self._guide = guide
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().window())
        self._guide._paint_clock(painter, 0)
        painter.end()


class SportsGuide(HoursAxis, QWidget):
    """See the module docstring."""

    toggled = pyqtSignal(object)                      # GameDTO: open or close its card
    played = pyqtSignal(object)                       # GameDTO, on now
    menuRequested = pyqtSignal(object, QPoint)        # GameDTO, where

    def __init__(self, boxes: list[GameBox], now: datetime, back: timedelta, bar: QScrollBar,
                 card: Optional[QWidget] = None, open_game: Optional[GameDTO] = None, parent=None):
        """*boxes* soonest first, and in the order wanted of those that start together.
        *back* is how much of the past is shown. *bar* scrolls the hours; the host has it,
        so a redraw stays at the same hour. *card* is *open_game*'s."""
        super().__init__(parent)
        self._cells = ChannelRowDelegate(self)        # the search list's fonts
        self._small, self._bold = self._cells._meta_font(self.font()), self._cells._title_font(self.font())
        self._now, self._clock = now, lambda: now     # one moment, until it is drawn again
        self._back = back
        self._ahead = max([b.stop - now for b in boxes] + [timedelta(hours=1)])
        self.bar = bar
        self.cuts = cuts_around([(b.start, b.stop) for b in boxes] + [(now - back, now)], *self.span())
        self.card, self.open_box = card, None
        self._over: Optional[GameBox] = None
        #: (top, box) per game.
        self.placed: list[tuple[int, GameBox]] = []
        y = CLOCK_H
        for row in in_rows(boxes, lambda b: (b.start, b.stop)):
            self.placed += [(y, b) for b in row]
            y += ROW_H
            opened = next((b for b in row if card is not None and b.game is open_game), None)
            if opened is not None:
                self.open_box, self._card_top = opened, y
                card.setParent(self)
                y += card.sizeHint().height() + 2 * _CARD_GAP
        for _top, box in self.placed:
            for widget in (box.bell, box.tag):
                if widget is not None:
                    widget.setParent(self)
        self._times, self._lefts = self._lay_out_hours()
        self.clock = _Clock(self)
        self.clock.resize(self.width(), CLOCK_H)
        self.setFixedHeight(y)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName("Games by time")
        bar.valueChanged.connect(self._place)

    # ── where things are ───────────────────────────────────────────────────

    def _room_for(self, box: GameBox) -> int:
        """How wide *box* must be to say everything on it."""
        small = QFontMetrics(self._small)
        first_line = _ICON + 5 + small.horizontalAdvance(f"{box.game.league} · {fmt_time(box.start)}")
        if box.tag is not None:
            first_line += box.tag.sizeHint().width() + 6
        words = max(first_line, QFontMetrics(self._bold).horizontalAdvance(box.title))
        return words + 2 * TEXT_PAD + BLOCK_GAP + 4 + (_BELL_W if box.bell is not None else 0)

    def _lay_out_hours(self) -> tuple[list[datetime], list[float]]:
        """Each half hour of the guide and how far along it is, unscrolled."""
        first, last = self.span()
        times = [first]
        while times[-1] < last:
            times.append(min(last, times[-1] + HALF_HOUR))
        halves = list(zip(times, times[1:]))
        kept = [not any(a <= start and stop <= b for a, b in self.cuts) for start, stop in halves]

        def parts(box: GameBox) -> list[float]:
            return [keep * max(timedelta(), min(stop, box.stop) - max(start, box.start)) / (stop - start)
                    for (start, stop), keep in zip(halves, kept)]
        half = QFontMetrics(self._bold).averageCharWidth() * _HALF_HOUR_LETTERS
        widths = with_room([keep * half * ((stop - start) / HALF_HOUR) for (start, stop), keep in zip(halves, kept)],
                           [(parts(b), self._room_for(b)) for b in sorted((b for _top, b in self.placed),
                                                                         key=lambda b: b.stop - b.start)])
        breaks = {stop for _start, stop in self.cuts if stop < last}
        lefts = [0.0]
        for (_start, stop), width in zip(halves, widths):
            lefts.append(lefts[-1] + width + (CUT_W if stop in breaks else 0))
        return times, lefts

    def _hours_width(self) -> int:
        return round(self._lefts[-1])

    def x_of(self, t: datetime) -> int:
        times, lefts = self._times, self._lefts
        t = max(times[0], min(times[-1], t))
        i = min(len(times) - 2, bisect_right(times, t) - 1)
        along = (t - times[i]) / (times[i + 1] - times[i])
        return round(lefts[i] + along * (lefts[i + 1] - lefts[i])) - self.bar.value()

    def _hour_text(self, t: datetime) -> str:
        """Midnight is called by its new day."""
        return local_weekday(t) if to_local(t).hour == 0 else fmt_time(t)

    def box_rect(self, top: int, box: GameBox) -> QRect:
        left, right = self.x_of(box.start), self.x_of(box.stop)
        return QRect(left + BLOCK_GAP // 2, top, max(0, right - left - BLOCK_GAP), _BOX_H)

    def _in_view(self, top: int, box: GameBox) -> QRect:
        """The part of a box between the guide's edges: what it says is written there."""
        return self.box_rect(top, box).intersected(QRect(0, top, self.width(), _BOX_H))

    def top_of(self, game: GameDTO) -> Optional[int]:
        return next((top for top, b in self.placed if b.game.id == game.id), None)

    def show_game(self, game: GameDTO) -> None:
        """Scroll the hours, if need be, so *game* starts in view."""
        top, box = next((top, b) for top, b in self.placed if b.game.id == game.id)
        rect = self.box_rect(top, box)
        if rect.left() < 0 or rect.right() > self.width():
            self.bar.setValue(self.bar.value() + rect.left() - ROW_H)

    def keep_clock(self, top: int) -> None:
        """The hours stay in view: *top* is where that starts, down this widget."""
        self.clock.move(0, max(0, min(top, self.height() - CLOCK_H)))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_bar()
            self._place()

    def _place(self, *_args) -> None:
        """Put the bells, tags, the open card and the clock where the hours now are."""
        for top, box in self.placed:
            seen = self._in_view(top, box)
            for widget, y in ((box.bell, top + (_BOX_H - 24) // 2), (box.tag, top + 2)):
                if widget is None:
                    continue
                if widget is box.bell:
                    widget.setFixedSize(_BELL_W, 24)
                else:
                    widget.adjustSize()
                right = seen.right() - (_BELL_W + 2 if widget is box.tag and box.bell is not None else 0)
                widget.move(right - widget.width() - 2, y)
                widget.setVisible(seen.width() >= _ROOM_FOR_BELL)
        if self.open_box is not None:
            width = min(self.width(), _CARD_W)
            x = max(0, min(self.box_rect(0, self.open_box).left(), self.width() - width))
            self.card.setGeometry(x, self._card_top, width, self.card.sizeHint().height())
            self.card.show()
        self.clock.resize(self.width(), CLOCK_H)
        self.clock.raise_()
        self.clock.update()
        self.update()

    def box_at(self, pos: QPoint) -> Optional[GameBox]:
        return next((b for top, b in self.placed if self.box_rect(top, b).contains(pos)), None)

    # ── painting ───────────────────────────────────────────────────────────

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._paint_lines(painter)
        drawn = [(top, box) for top, box in self.placed if event.rect().intersects(QRect(0, top, self.width(), ROW_H))]
        for top, box in drawn:
            self._paint_box(painter, top, box)
        self._paint_cuts(painter)
        self._paint_now(painter, self._now, CLOCK_H - 6)
        for top, box in drawn:                    # over the line, which crosses every game on now
            self._paint_words(painter, top, box)
        painter.end()

    def _paint_box(self, painter, top: int, box: GameBox) -> None:
        rect, game = self.box_rect(top, box), box.game
        lit = box is self._over or box is self.open_box
        colour = _theme.COLOR_OK if box.alerted else _theme.COLOR_ACCENT if box.on else _theme.COLOR_LINE
        sure = game.level == 1                        # dashed, as in the list, when it is not
        painter.setPen(QPen(to_qcolor(colour), 1, Qt.PenStyle.SolidLine if sure else Qt.PenStyle.DashLine))
        painter.setBrush(to_qcolor(_theme.COLOR_BG_SECTION))
        painter.drawRoundedRect(rect, _RADIUS, _RADIUS)
        if lit and box.on:
            painter.setBrush(to_qcolor(_theme.COLOR_ROW_HOVER_FILL))
            painter.drawRoundedRect(rect, _RADIUS, _RADIUS)

    def _paint_words(self, painter, top: int, box: GameBox) -> None:
        seen, game = self._in_view(top, box), box.game
        if seen.width() < _ROOM_FOR_WORDS:
            return
        small, bold = QFontMetrics(self._small), QFontMetrics(self._bold)
        x, right = seen.left() + TEXT_PAD, seen.right() - TEXT_PAD
        shown = seen.width() >= _ROOM_FOR_BELL
        beside = _BELL_W if box.bell is not None and shown else 0
        icon = _icon_utils.role_pixmap(f"sport_{game.sport}", _theme.COLOR_ROW_META, _ICON)
        after = x
        if not icon.isNull():
            painter.drawPixmap(QRect(x, top + 5, _ICON, _ICON), icon)
            after += _ICON + 5
        room = right - after - beside - (box.tag.width() + 4 if box.tag is not None and shown else 0)
        if room > 0:
            # The time says when it starts; the league gives way when there is no room for both.
            when = fmt_time(box.start)
            league = small.elidedText(game.league, Qt.TextElideMode.ElideRight,
                                      max(0, room - small.horizontalAdvance(f" · {when}")))
            text = small.elidedText(f"{league} · {when}" if league else when, Qt.TextElideMode.ElideRight, room)
            self._cells._draw_text(painter, QRect(after, top + 2, room, small.height()), text,
                                   _theme.COLOR_ROW_META, self._small)
        room = right - x - beside
        if room > 0:
            self._cells._draw_text(painter, QRect(x, top + _BOX_H - bold.height() - 3, room, bold.height()),
                                   bold.elidedText(box.title, Qt.TextElideMode.ElideRight, room),
                                   _theme.COLOR_TEXT_HI if box.on else _theme.COLOR_ROW_TITLE, self._bold)

    # ── pointer ────────────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        box = self.box_at(event.position().toPoint())
        if box is not None and box.on and event.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit(box.game)
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt API)
        box = self.box_at(event.position().toPoint())
        if box is not None and box.on and event.button() == Qt.MouseButton.LeftButton:
            self.played.emit(box.game)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._point_at(self.box_at(event.position().toPoint()))

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._point_at(None)
        super().leaveEvent(event)

    def _point_at(self, box: Optional[GameBox]) -> None:
        cursor_affordance.set_clickable(self, box is not None and box.on)
        if box is not self._over:
            self._over = box
            self.update()

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        box = self.box_at(event.pos())
        if box is not None:
            self.menuRequested.emit(box.game, event.globalPos())

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            text = self.tip(event.pos())
            QToolTip.showText(event.globalPos(), text, self) if text else QToolTip.hideText()
            return True
        return super().event(event)

    def tip(self, pos: QPoint) -> str:
        """What the pointer is over, in words."""
        for area, start, stop in self.cut_rects():
            if area.contains(pos):
                return f"No games from {when_text(start)} to {when_text(stop)}"
        box = self.box_at(pos)
        if box is None:
            return ""
        game, n = box.game, len(box.game.playable)
        lines = [game.matchup, f"{sports_catalog.sport_label(game.sport)} · {game.league}",
                 f"{'Started' if box.on else 'Starts'} {when_text(box.start)} · {n} channel{'' if n == 1 else 's'}"]
        if game.level != 1:
            lines.append("Only one collection lists this game, so it is less certain")
        if box.on:
            lines.append("Click to collapse its channels" if box is self.open_box
                         else "Click to list its channels, double-click to play")
        return "\n".join(lines)
