"""A widget that says when it is clicked: one mixin for the app's clickable labels and frames.

There were six copies (ledger D74). They differed by accident: some took a right-click as a
click too, and one had no hand cursor. Mix it in FIRST::

    class ClickableLabel(Clickable, QLabel): ...

An instance-level ``mousePressEvent`` assignment does not override Qt's virtual dispatch,
so this has to be a real base class.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QFrame, QLabel

from streamselect.gui import cursor_affordance


class Clickable:
    """Emits :attr:`clicked` on a left press nothing inside took, and has the hand cursor."""

    clicked = pyqtSignal()

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        cursor_affordance.set_clickable(self)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        if event.button() == Qt.MouseButton.LeftButton:  # a right-click is for a menu
            self.clicked.emit()
        super().mousePressEvent(event)


class ClickableLabel(Clickable, QLabel):
    """A label that can be clicked."""


class ClickableFrame(Clickable, QFrame):
    """A frame that can be clicked anywhere, except on a button inside it."""
