"""Buttons a sidebar group heading carries on its right."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import QPushButton

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme


def forget_group_button(label: str, on_click) -> QPushButton:
    """The small trash button on a dated group's heading: forgets the rows under it."""
    forget = QPushButton()
    forget.setFixedSize(20, 20)
    forget.setToolTip(f"Forget everything under {label}")
    forget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    # A VECTOR glyph, not the delete_icon emoji: an emoji set as a button's TEXT is
    # drawn at the font size and clips inside a 20x20 button (ledger F13). Painted
    # through style_fn so it recolours on a palette switch, in the role's own resting
    # colour, which is what the contrast guard reads.
    def _paint_glyph() -> str:
        _icon_utils.set_button_icon(forget, "delete", color=_theme.COLOR_TEXT)
        forget.setIconSize(QSize(13, 13))
        return _theme.HISTORY_GROUP_FORGET_BUTTON

    _theme.style_fn(forget, _paint_glyph)
    forget.clicked.connect(lambda _checked=False: on_click())
    return forget
