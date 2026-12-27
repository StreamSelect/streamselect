"""The Sports view's side list: go to a sport or league, search, edit, or collapse it.

Design "Switching sports", option B, with two modes (owner, 2026-12-25). Normally
a click on a row goes to it in the games beside it. Edit adds a tick box to every
sport and league to choose what is listed; Done goes back. Collapsed, a strip of
sport icons still goes to each sport.

This module only draws and reports clicks: it is handed :class:`PickerRow` and
:class:`StripItem` lists and knows nothing about games. What is listed, ticked or
found is decided in ``sports_view_picking.SportsPickingMixin``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtWidgets import QLabel, QPushButton

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui.side_list import PickerRow, PickingSideList, alerts_words, set_flag

#: Wait for typing to pause: each search re-reads every listed game's channels.
SEARCH_DEBOUNCE_MS = 150


@dataclass(frozen=True)
class StripItem:
    sport: str
    label: str
    live: int
    count: int
    alerts_on: int = 0


class SportsPicker(PickingSideList):
    """The side list and its collapsed strip; see the module docstring."""

    LIST_NAME = "sports list"
    FIND_TIP = "Search every sport"
    LIST_MARGINS = (12, 12, 6, 10)
    STRIP_MARGINS = (10, 12, 4, 10)
    SEARCH_TEXT = "Search sports…"
    SEARCH_TIP = "Find a sport, league, team, broadcast or channel in every sport, ticked or not"
    SEARCH_DEBOUNCE_MS = SEARCH_DEBOUNCE_MS
    SEARCHING = "Searching every sport"
    EDIT_TIP = "Choose the sports and leagues to list"
    ALL_TIP = "Show every sport and league"
    NONE_TIP = "Untick everything, then pick what you want"

    # ── content ────────────────────────────────────────────────────────────

    def show_rows(self, rows: list[PickerRow], strip: list[StripItem]) -> None:
        """Draw *rows* and *strip*. The view redraws every minute, so rows that only
        changed their numbers or tick are updated in place and keep focus and scroll."""
        self._show_list(rows)
        self._show_strip({item.sport: item for item in strip})
        self.set_current(self._current)

    def set_current(self, key: Optional[tuple]) -> None:
        """Highlight the row for *key*, else the nearest one above it that is drawn."""
        self._current = key
        at = None if key is None or self.editing else next(
            (k for k in (key, ("league", *key[1:3]), ("sport", key[1])) if k in self.rows), None)
        for k, row in self.rows.items():
            row.set_current(k == at)
        for sport, button in self.strip_buttons.items():
            set_flag(button, "current", key is not None and sport == key[1])

    def _strip_button(self, item: StripItem) -> QPushButton:
        glyph = QLabel()
        _icon_utils.set_label_icon(glyph, f"sport_{item.sport}", 18)
        listed = ", ".join(t for t in (f"{item.count} listed", f"{item.live} on now" if item.live else "",
                                       alerts_words(item.alerts_on)) if t)
        button = self._strip_tile(glyph, str(item.live or item.count or ""), f"Go to {item.label} ({listed})",
                                  f"Go to {item.label}", live=bool(item.live), alert=bool(item.alerts_on))
        button.clicked.connect(lambda _c=False, s=item.sport: self.nameClicked.emit(("sport", s)))
        return button
