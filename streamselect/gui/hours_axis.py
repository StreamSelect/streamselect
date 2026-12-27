"""The hours along a guide: where a time is, the clock above them, the breaks where hours
are left out, and the line at the time it is now.

:class:`HoursAxis` is mixed into a painted widget: the channels' timeline
(``guide_timeline``) and the games' (``sports_guide``). The widget has ``bar`` (the
horizontal scroll bar), ``cuts``, ``_back`` / ``_ahead`` (how far the hours reach from
now), ``_clock``, ``_cells`` (the delegate whose fonts are used) and ``_small``, set as it paints, and ``tip(pos)``: what the
pointer is over, in words.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from PyQt6.QtCore import QEvent, QRect, Qt
from PyQt6.QtGui import QFontMetrics, QPen
from PyQt6.QtWidgets import QToolTip

from streamselect.core.epg_utils import fmt_time, to_local, when_text
from streamselect.gui import theme as _theme
from streamselect.gui.token_color import to_qcolor

CLOCK_H = 26
BLOCK_GAP, TEXT_PAD = 2, 6
#: The break shown where hours are left out.
CUT_W = 26


class HoursAxis:
    """See the module docstring."""

    #: What stands left of the hours and never scrolls.
    names_w = 0
    #: Characters of a title that fit on one line of a half-hour box.
    half_hour_chars = 16

    def _hour_text(self, t: datetime) -> str:
        """What the clock calls the full hour *t*."""
        return fmt_time(t)

    def span(self) -> tuple[datetime, datetime]:
        now = self._clock()
        return now - self._back, now + self._ahead

    def x_of(self, t: datetime) -> int:
        first, last = self.span()
        t = max(first, min(last, t))
        passed = [(start, stop) for start, stop in self.cuts if start < t]
        breaks = CUT_W * sum(stop <= t for _start, stop in passed)
        shown = t - first - self._left_out(passed, first, t)
        whole = last - first - self._left_out(self.cuts, first, last)
        return self.names_w + breaks + round(shown / whole * (self._hours_width() - CUT_W * len(self.cuts))) - self.bar.value()

    @staticmethod
    def _left_out(cuts, first: datetime, last: datetime) -> timedelta:
        return sum((max(timedelta(), min(stop, last) - max(start, first)) for start, stop in cuts), timedelta())

    def _hours_width(self) -> int:
        """How wide every hour together is: the room there is, or more to keep titles readable."""
        fm = QFontMetrics(self._cells._meta_font(self.font()))
        half_hour = fm.averageCharWidth() * self.half_hour_chars + 2 * TEXT_PAD + BLOCK_GAP
        if self.cuts:                             # to scale, however little is left
            kept = self._back + self._ahead - self._left_out(self.cuts, *self.span())
            return round(half_hour * (kept / timedelta(minutes=30))) + CUT_W * len(self.cuts)
        halves = (self._back + self._ahead) / timedelta(minutes=30)
        return max(self.width() - self.names_w, round(half_hour * halves))

    def _fit_bar(self) -> None:
        room = max(1, self.width() - self.names_w)
        self.bar.setRange(0, max(0, self._hours_width() - room) if self.width() > self.names_w else 0)
        self.bar.setPageStep(room)
        self.bar.setSingleStep(max(1, room // 8))
        self.bar.setVisible(self.bar.maximum() > 0)

    def cut_rects(self) -> list[tuple[QRect, datetime, datetime]]:
        """The breaks in view, each with the time it leaves out. The end of the guide is
        left out without one."""
        last = self.span()[1]
        return [(QRect(x, 0, CUT_W, self.height()), start, stop) for start, stop in self.cuts
                if stop < last and (x := self.x_of(stop) - CUT_W) + CUT_W > self.names_w and x < self.width()]

    def _hours(self):
        """``(x, time)`` of each full hour in view."""
        first, last = self.span()
        local = to_local(first)
        t = first - timedelta(minutes=local.minute, seconds=local.second, microseconds=local.microsecond)
        t += timedelta(hours=t < first)
        while t < last:
            if self.names_w <= (x := self.x_of(t)) <= self.width() and not any(a <= t < b for a, b in self.cuts):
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
            text = self._hour_text(t)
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
            painter.fillRect(area.intersected(QRect(self.names_w, 0, self.width(), self.height())), self.palette().window())
            if (x := area.center().x()) > self.names_w:
                painter.setPen(QPen(to_qcolor(_theme.COLOR_MUTED_2), 1, Qt.PenStyle.DashLine))
                painter.drawLine(x, CLOCK_H, x, self.height())

    def _paint_now(self, painter, now: datetime, top: int) -> None:
        """The line at *now*, from *top* down."""
        x = self.x_of(now)
        if x >= self.names_w and not any(start <= now < stop for start, stop in self.cuts):
            painter.setPen(QPen(to_qcolor(_theme.COLOR_OK), 2))
            painter.drawLine(x, top, x, self.height())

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

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            text = self.tip(event.pos())
            QToolTip.showText(event.globalPos(), text, self) if text else QToolTip.hideText()
            return True
        return super().event(event)
