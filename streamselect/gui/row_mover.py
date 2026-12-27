"""Moving a row among its neighbours: drag its handle, or press Ctrl+Up or Ctrl+Down on it.

The one way any list in the app is put in your own order: Sports' side list, Discover's
shelves, the sidebar sections in Settings and the preferred prefixes (owner, 2026-12-27).
The rows are :class:`~streamselect.gui.side_list._Row`; this decides where one lands, draws
the line there and reports the new order. The host stores it and draws the rows again.
"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QFrame, QScrollArea, QWidget

from streamselect.gui import theme as _theme


class RowMover:
    """*rows* gives the drawn rows by key, all laid out in *body*. *moved* is told a row and
    its neighbours, by key, in their new order. *scroll* follows a drag near its edges."""

    def __init__(self, body: QWidget, rows: Callable[[], dict], moved: Callable[[list], None],
                 scroll: Optional[QScrollArea] = None) -> None:
        self._body, self._rows, self._moved, self._scroll = body, rows, moved, scroll
        self.line: Optional[QFrame] = None

    def wire(self, row) -> None:
        row.dragged.connect(self._show)
        row.dropped.connect(self._drop)
        row.nudged.connect(self._nudge)

    def _kin(self, key: tuple) -> list[tuple]:
        """The draggable rows under the same parent as *key*, it included."""
        return [k for k, r in self._rows().items() if r.spec.drag and k[0] == key[0] and k[1:-1] == key[1:-1]]

    def _place(self, key: tuple, y: int) -> tuple[list[tuple], int, int]:
        """``(its neighbours without it, the place among them, where to draw the line)`` for
        row *key* let go at global *y*."""
        rows = self._rows()
        y = self._body.mapFromGlobal(QPoint(0, y)).y()
        kin = self._kin(key)
        tops = [rows[k].geometry() for k in kin]
        at = next((i for i, g in enumerate(tops) if y < g.center().y()), len(kin))
        if at < len(kin):
            line = tops[at].top()
        else:                                    # after the last one and everything under it
            line = 1 + max(r.geometry().bottom() for k, r in rows.items() if k[1:len(kin[-1])] == kin[-1][1:])
        return [k for k in kin if k != key], at - (key in kin[:at]), line

    def _show(self, key: tuple, y: int) -> None:
        """A line where the row would go; the list scrolls when the pointer nears its edge."""
        if self.line is None:
            self.line = QFrame(self._body)
            _theme.style_fn(self.line, lambda: f"background: {_theme.COLOR_ACCENT}; border: none;")
        _others, _at, line = self._place(key, y)
        self.line.setGeometry(0, max(0, line - 1), self._body.width(), 2)
        self.line.show()
        self.line.raise_()
        if self._scroll is None:
            return
        port, bar = self._scroll.viewport(), self._scroll.verticalScrollBar()
        here, step = port.mapFromGlobal(QPoint(0, y)).y(), self._rows()[key].height()
        if here < step:
            bar.setValue(bar.value() - step // 2)
        elif here > port.height() - step:
            bar.setValue(bar.value() + step // 2)

    def _drop(self, key: tuple, y: int) -> None:
        if self.line is not None:
            self.line.hide()
        others, at, _line = self._place(key, y)
        self._tell(key, [*others[:at], key, *others[at:]])

    def _nudge(self, key: tuple, step: int) -> None:
        """One place up (-1) or down (+1)."""
        others = [k for k in self._kin(key) if k != key]
        at = max(0, min(len(others), self._kin(key).index(key) + step))
        self._tell(key, [*others[:at], key, *others[at:]])

    def _tell(self, key: tuple, order: list[tuple]) -> None:
        if order != self._kin(key):
            self._moved(order)
