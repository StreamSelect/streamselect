"""The list widget What's On is shown in: pointer, keyboard and what stays put on a reload.

:mod:`streamselect.gui.guide_rows` decides and draws the rows; this turns a press into
what it was on. The buttons on a row are painted, not widgets (a thousand rows), so each
press and tooltip asks the delegate which part of the row it hit.
"""

from __future__ import annotations

import textwrap

from PyQt6.QtCore import QEvent, QItemSelection, QItemSelectionModel, QPoint, Qt, pyqtSignal
from PyQt6.QtWidgets import QAbstractItemView, QFrame, QListView, QToolTip

from streamselect.core.epg_utils import fmt_time, now_utc, remaining_str
from streamselect.core.guide_hidden import CHANNEL as HID_CHANNEL
from streamselect.core.guide_hidden import REGION
from streamselect.core.guide_hidden import SHOW as HID_SHOW
from streamselect.gui import cursor_affordance
from streamselect.gui.guide_rows import CHANNEL, END, HEADER, NAMELESS, ROW_ROLE, SHOW, GuideRow, GuideRowDelegate, GuideRowsModel
from streamselect.gui.recording_indicators import indicator_for

#: Characters to a line of a description in a tooltip: Qt draws plain text unwrapped.
_TIP_CHARS = 70

#: Why a row is hidden, in words.
_WHY = {HID_SHOW: "this show", HID_CHANNEL: "this channel", REGION: "this region"}


def _hidden_words(row: GuideRow) -> str:
    return "You hid " + " and ".join(_WHY[r] for r in row.hidden)


class GuideShowList(QListView):
    """Every signal carries the :class:`GuideRow` it is about."""

    picked = pyqtSignal(object)            # a show or channel became the current one
    played = pyqtSignal(object)            # double-click or Enter
    toggled = pyqtSignal(object)           # a country, a show's channels or the nameless group
    hideRequested = pyqtSignal(object)
    recordRequested = pyqtSignal(object)
    menuRequested = pyqtSignal(list, QPoint)   # the selected rows, where to open it
    headingMenuRequested = pyqtSignal(object, QPoint)   # a region's heading, where to open it
    topChanged = pyqtSignal(str)           # the region at the top of the list

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMouseTracking(True)
        self._model = GuideRowsModel(self)
        self.setModel(self._model)
        self.rows_delegate = GuideRowDelegate(self)
        self.setItemDelegate(self.rows_delegate)
        self._loading = False
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self._top = ""
        self.verticalScrollBar().valueChanged.connect(self._tell_top)

    # ── rows ───────────────────────────────────────────────────────────────

    @property
    def rows(self) -> list[GuideRow]:
        return self._model.rows

    def set_rows(self, rows: list[GuideRow]) -> None:
        """Show *rows*. The place, the current row and the selection stay where they were:
        this runs every minute under someone reading the list."""
        chosen = {r.key for r in self.selected_rows()}
        current = self._row(self.currentIndex())
        place = self.verticalScrollBar().value()
        self._loading = True
        try:
            self._model.set_rows(rows)
            selection = QItemSelection()
            for i, row in enumerate(rows):
                index = self._model.index(i)
                if row.key in chosen:
                    selection.select(index, index)
                if current is not None and row.key == current.key:
                    self.selectionModel().setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)
            self.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            self.doItemsLayout()
            self.verticalScrollBar().setValue(place)
        finally:
            self._loading = False
        self._tell_top()

    def _tell_top(self, *_args) -> None:
        row = self._row(self.indexAt(QPoint(4, 4)))
        code = row.key[1] if row is not None else ""
        if code != self._top:
            self._top = code
            self.topChanged.emit(code)

    @property
    def top_region(self) -> str:
        return self._top

    def go_to(self, code: str) -> None:
        """Bring *code*'s heading to the top."""
        for i, row in enumerate(self._model.rows):
            if row.key == (HEADER, code):
                self.scrollTo(self._model.index(i), QAbstractItemView.ScrollHint.PositionAtTop)
                return

    def set_density(self, density: str) -> None:
        if density != self.rows_delegate.density:
            self.rows_delegate.set_density(density)
            self.scheduleDelayedItemsLayout()

    def set_recordings(self, progress_rows: list) -> None:
        """What is recording or due to: redrawn only when that changed (asked every 2 s)."""
        def said(rows) -> list:
            return [(r.channel_id, r.state, r.starts_at, r.ends_at) for r in rows]
        if said(progress_rows) != said(self._model.recordings):
            self._model.recordings = list(progress_rows)
            self.viewport().update()

    @staticmethod
    def _row(index):
        return index.data(ROW_ROLE) if index.isValid() else None

    def selected_rows(self) -> list[GuideRow]:
        """The selected shows and channels, top to bottom."""
        found = (self._row(i) for i in sorted(self.selectionModel().selectedIndexes(), key=lambda i: i.row()))
        return [r for r in found if r is not None and r.channel is not None]

    # ── pointer ────────────────────────────────────────────────────────────

    def _part(self, pos: QPoint) -> tuple:
        index = self.indexAt(pos)
        row = self._row(index)
        if row is None:
            return None, ""
        return row, self.rows_delegate.part_at(self.visualRect(index), index, self.font(), pos)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and not event.modifiers():
            row, part = self._part(event.position().toPoint())
            if row is not None and (row.clickable or part == "more"):
                self.toggled.emit(row)
                return
            if part == "hide":
                self.hideRequested.emit(row)
                return
            if part == "record":
                self.recordRequested.emit(row)
                return
            if row is not None and self.currentIndex() == self.indexAt(event.position().toPoint()):
                self.picked.emit(row)      # a second click opens it again in the details pane
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt API)
        row, part = self._part(event.position().toPoint())
        if part in ("more", "hide", "record") or (row is not None and row.channel is None):
            self.mousePressEvent(event)    # two quick clicks on a button are two presses
        elif row is not None:
            self.played.emit(row)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        row, part = self._part(event.position().toPoint())
        cursor_affordance.set_clickable(
            self.viewport(), row is not None and (row.clickable or part in ("more", "hide", "record")))
        super().mouseMoveEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        under = self._row(self.indexAt(event.pos()))
        if under is not None and under.kind == HEADER:
            self.headingMenuRequested.emit(under, event.globalPos())
        elif rows := self.selected_rows():
            self.menuRequested.emit(rows, event.globalPos())

    def viewportEvent(self, event) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.ToolTip:
            row, part = self._part(event.pos())
            text = self.tip(row, part) if row is not None else ""
            QToolTip.showText(event.globalPos(), text, self) if text else QToolTip.hideText()
            return True
        return super().viewportEvent(event)

    def tip(self, row: GuideRow, part: str) -> str:
        """What the pointer is over, in words."""
        verb = "Expand" if row.shut else "Collapse"
        if row.kind == HEADER:
            return f"{verb} {row.label}"
        if row.kind == END:
            return ""
        if row.kind == NAMELESS:
            return f"{verb} the channels whose guide doesn't say what is on"
        if part == "more":
            return f"{'Show' if row.shut else 'Collapse'} the other channels showing this"
        if part == "hide":
            return ("Hide this show, its channel or its region from the guide" if not row.hidden
                    else f"{_hidden_words(row)}. Click to bring it back.")
        if part == "record":
            return indicator_for(row.channel_id, row.start, row.stop, self._model.recordings)[1]
        if part == "quality":
            return row.channel.quality_tip
        times = f"{fmt_time(row.start)}–{fmt_time(row.stop)}"
        if row.start <= now_utc():
            times += f" · {remaining_str(row.stop, now_utc())}"
        about = "\n" + textwrap.fill(row.airing.description, _TIP_CHARS) if row.kind == SHOW and row.airing.description else ""
        return f"{row.title}\n{row.channel.name or row.channel.title}\n{times}{about}\nDouble-click to play" + (
            f"\n{_hidden_words(row)}" if row.hidden else "") + (
            "\n" + textwrap.fill(row.channel.unsure_tip, _TIP_CHARS) if row.channel.listed_as else "")

    # ── keyboard ───────────────────────────────────────────────────────────

    def _on_current_changed(self, current, _previous) -> None:
        row = self._row(current)
        if not self._loading and row is not None and row.channel is not None:
            self.picked.emit(row)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        row = self._row(self.currentIndex())
        key = event.key()
        if row is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            (self.toggled if row.channel is None else self.played).emit(row)
        elif (row is not None and key in (Qt.Key.Key_Left, Qt.Key.Key_Right)
              and (row.channel is None or row.count)
              and row.shut == (key == Qt.Key.Key_Right)):
            self.toggled.emit(row)
        else:
            super().keyPressEvent(event)


__all__ = ["CHANNEL", "GuideShowList"]
