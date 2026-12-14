"""How Favorites, History and the Watch Queue show a title that will not play.

One look for all three, which decide availability the same way
(``data/conditions/availability.py``): the row dimmed, and a tooltip saying a
double-click searches the other sources. Favorites and the Queue each carried
their own copy of the dimming; History had none.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

#: On the list ITEM: the row widget is mouse-transparent, so the item shows it.
UNAVAILABLE_TOOLTIP = "Not available on its source — double-click to find it on another source."

#: Opacity, not a colour literal: a custom item widget ignores the item's
#: foreground role, so the whole row is made translucent instead.
_DIM = 0.45


def dim_row(row: QWidget) -> None:
    """Dim an unavailable row."""
    effect = QGraphicsOpacityEffect(row)
    effect.setOpacity(_DIM)
    row.setGraphicsEffect(effect)
