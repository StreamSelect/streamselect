"""The guide list's column headings, over one-line rows: click one to order by it.

They stand where the rows' own columns do, which only the row painter knows, so they ask
it (``GuideRowDelegate.box``). Taller rows put the channel under the show and have no
columns; there the Order menu alone orders them.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRect, pyqtSignal
from PyQt6.QtWidgets import QWidget

from streamselect.gui.channel_list_section_band import CARET_OPEN
from streamselect.gui.guide_rows import SHOW
from streamselect.gui.guide_show_list import GuideShowList
from streamselect.gui.region_picker import RegionPicker

#: (the order, its heading, the part of a row it stands over)
_HEADS = (("ending", "Ends", "bar"), ("name", "Show", "title"), ("channel", "Channel", "meta"),
          ("quality", "Quality", "quality"))


class GuideColumnHeads(QWidget):
    picked = pyqtSignal(str)                      # the order

    def __init__(self, rows: GuideShowList) -> None:
        super().__init__()
        self._list, self._order = rows, ""
        self.buttons = {}
        for order, text, _part in _HEADS:
            button = RegionPicker._link(text, f"Order by {text.lower()}")
            button.setParent(self)
            button.clicked.connect(lambda _c=False, o=order: self.picked.emit(o))
            self.buttons[order] = button
        rows.viewport().installEventFilter(self)  # its columns move when it is resized
        self.setFixedHeight(max(b.sizeHint().height() for b in self.buttons.values()))

    def show_order(self, order: str) -> None:
        self._order = order
        self.place()

    def place(self) -> None:
        """Put each heading over its column."""
        at = next((i for i, row in enumerate(self._list.rows) if row.kind == SHOW), None)
        if at is None:
            return
        area = QRect(0, 0, self._list.viewport().width(), self.height())
        box = self._list.rows_delegate.box(area, self._list.model().index(at), self._list.font())
        for order, text, part in _HEADS:
            button = self.buttons[order]
            button.setText(f"{text} {CARET_OPEN}" if order == self._order else text)
            button.adjustSize()
            inset = button.contentsRect().left() + (button.width() - button.fontMetrics().horizontalAdvance(button.text())) // 2
            button.move(getattr(box, part).left() - inset, 0)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.Resize:
            self.place()
        return super().eventFilter(watched, event)
