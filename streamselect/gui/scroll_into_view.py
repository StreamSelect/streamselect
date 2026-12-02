"""Scroll a scroll area so one of its widgets is in view: the whole widget if it
fits, else its top. Used when a user opens something below or above the screen
(a Discover shelf, owner's tester 2026-12-01)."""

from __future__ import annotations

from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QScrollArea, QWidget


def bring_into_view(area: QScrollArea, widget: QWidget, margin: int = 8, *,
                    keep: int | None = None) -> None:
    """Leave *area* alone when *widget* is already wholly visible; otherwise scroll the
    least distance that shows all of it, or its top when it is taller than the view.

    *keep*: a y (in the area's content) that must stay on screen, such as the tile the
    user clicked. The page never scrolls past it, so what opened stays under the
    pointer instead of the page jumping (owner, 2026-12-01)."""
    inner = area.widget()
    if inner is None or not widget.isVisible() or not inner.isAncestorOf(widget):
        return
    bar = area.verticalScrollBar()
    top = widget.mapTo(inner, QPoint(0, 0)).y() - margin
    bottom = top + widget.height() + 2 * margin
    view = area.viewport().height()
    if top < bar.value():
        bar.setValue(top)
    elif bottom > bar.value() + view:
        target = top if bottom - top > view else bottom - view
        bar.setValue(target if keep is None else min(target, keep - margin))
