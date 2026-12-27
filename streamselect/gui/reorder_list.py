"""A short list you put in your own order: each row has a handle, and may have a tick box
and small buttons. The same rows as Sports' side list, moved the same way."""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from streamselect.gui.row_mover import RowMover
from streamselect.gui.side_list import ALL_TICKED, NONE, PickerRow, _Row


class ReorderList(QWidget):
    changed = pyqtSignal()                     # moved or ticked by the user
    actionClicked = pyqtSignal(tuple, str)     # row key, the button's icon role

    def __init__(self, name: str = "") -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.rows: dict[tuple, _Row] = {}
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        self.mover = RowMover(self, lambda: self.rows, self._on_moved)

    def set_rows(self, specs: Iterable[PickerRow]) -> None:
        for row in self.rows.values():
            self._lay.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = {}
        for spec in specs:
            row = self.rows[spec.key] = _Row(spec)
            row.ticked.connect(self.set_ticked)
            row.nameClicked.connect(self._on_name)
            row.actionClicked.connect(self.actionClicked)
            self.mover.wire(row)
            self._lay.addWidget(row)

    def specs(self) -> list[PickerRow]:
        """The rows as they stand, in order."""
        return [row.spec for row in self.rows.values()]

    def set_ticked(self, key: tuple, on: bool) -> None:
        self.rows[key].update_to(replace(self.rows[key].spec, tick=ALL_TICKED if on else NONE))
        self.changed.emit()

    def _on_name(self, key: tuple) -> None:
        """Clicking a row's name is clicking its tick box."""
        tick = self.rows[key].spec.tick
        if tick is not None:
            self.set_ticked(key, tick == NONE)

    def _on_moved(self, order: list[tuple]) -> None:
        focused = next((key for key, row in self.rows.items() if row.hasFocus()), None)
        self.set_rows([self.rows[key].spec for key in order])
        if focused is not None:
            self.rows[focused].setFocus()      # the next Ctrl+Up is for it too
        self.changed.emit()
