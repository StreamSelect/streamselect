"""The "Advanced" button that opens and collapses a Settings group of technical values."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QToolButton, QWidget

from streamselect.gui import cursor_affordance
from streamselect.gui import icon_utils as _icon_utils


class AdvancedToggle(QToolButton):
    """Starts collapsed; a click opens or collapses *box*."""

    def __init__(self, box: QWidget, text: str = "Advanced", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._box = box
        self.setText(text)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        cursor_affordance.set_clickable(self)
        self.clicked.connect(self._flip)
        self.set_open(False)

    def _flip(self) -> None:
        self.set_open(self._box.isHidden())

    def set_open(self, open_: bool) -> None:
        self._box.setVisible(open_)
        _icon_utils.set_button_icon(self, "collapse" if open_ else "expand")
        self.setToolTip("Collapse the advanced settings" if open_ else "Expand the advanced settings")
