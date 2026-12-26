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

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.side_list import CollapsingSideList, PickerRow, alerts_words, set_flag

#: Wait for typing to pause: each search re-reads every listed game's channels.
SEARCH_DEBOUNCE_MS = 150


@dataclass(frozen=True)
class StripItem:
    sport: str
    label: str
    live: int
    count: int
    alerts_on: int = 0


class SportsPicker(CollapsingSideList):
    """The side list and its collapsed strip; see the module docstring."""

    LIST_NAME = "sports list"
    FIND_TIP = "Search every sport"
    LIST_MARGINS = (12, 12, 6, 10)
    STRIP_MARGINS = (10, 12, 4, 10)

    editingChanged = pyqtSignal(bool)
    allClicked = pyqtSignal()
    noneClicked = pyqtSignal()

    def __init__(self, collapsed: bool = False, parent: Optional[QWidget] = None) -> None:
        self.editing = False
        super().__init__(collapsed, parent)

    def _build_head(self, col: QVBoxLayout) -> None:
        col.addWidget(self._make_search(
            "Search sports…", "Find a sport, league, team, broadcast or channel in every sport, ticked or not",
            SEARCH_DEBOUNCE_MS))
        bar = QHBoxLayout()
        bar.setContentsMargins(2, 4, 2, 4)
        bar.setSpacing(12)
        self.edit_button = self._link("Edit", "Choose the sports and leagues to list")
        self.edit_button.clicked.connect(lambda: self.set_editing(not self.editing))
        self.all_button = self._link("Select all", "Show every sport and league")
        self.all_button.clicked.connect(self.allClicked)
        self.none_button = self._link("Select none", "Untick everything, then pick what you want")
        self.none_button.clicked.connect(self.noneClicked)
        self.searching_label = QLabel("Searching every sport")
        _theme.style(self.searching_label, "TEXT_SM_MUTED")
        for w in (self.all_button, self.none_button, self.searching_label):
            w.hide()
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.edit_button)
        bar.addWidget(self._make_collapse_button())
        col.addLayout(bar)

    def _busy(self) -> bool:
        return super()._busy() or self.editing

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

    def set_editing(self, on: bool) -> None:
        """Edit (tick boxes on every sport and league) or Done."""
        if on != self.editing:
            self.editing = on
            self.edit_button.setText("Done" if on else "Edit")
            self.edit_button.setToolTip("Go back to the list" if on else "Choose the sports and leagues to list")
            self._show_tools()
            self.editingChanged.emit(on)
            self._apply_collapsed()

    def _show_tools(self) -> None:
        searching = bool(self.search.current_filter())
        for w in (self.all_button, self.none_button):
            w.setVisible(self.editing and not searching)
        self.searching_label.setVisible(searching)

    def _strip_button(self, item: StripItem) -> QPushButton:
        button = QPushButton()
        button.setFixedSize(40, 44)
        set_flag(button, "current", False)            # set_current marks the one on screen
        set_flag(button, "alertOn", bool(item.alerts_on))
        _theme.style(button, "SIDE_LIST_STRIP_ITEM")
        listed = ", ".join(t for t in (f"{item.count} listed", f"{item.live} on now" if item.live else "",
                                       alerts_words(item.alerts_on)) if t)
        button.setToolTip(f"Go to {item.label} ({listed})")
        button.setAccessibleName(f"Go to {item.label}")
        button.clicked.connect(lambda _c=False, s=item.sport: self.nameClicked.emit(("sport", s)))
        col = QVBoxLayout(button)
        col.setContentsMargins(0, 4, 0, 3)
        col.setSpacing(1)
        glyph = QLabel()
        _icon_utils.set_label_icon(glyph, f"sport_{item.sport}", 18)
        col.addWidget(glyph, 0, Qt.AlignmentFlag.AlignCenter)
        line = QWidget()
        h = QHBoxLayout(line)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        if item.live:
            mark = QLabel()
            _icon_utils.set_label_icon(mark, "live", 10)
            h.addWidget(mark)
        button.number = QLabel(str(item.live or item.count or ""))
        _theme.style(button.number, "TEXT_SM_MUTED")
        h.addWidget(button.number)
        col.addWidget(line, 0, Qt.AlignmentFlag.AlignCenter)
        for w in (glyph, line):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        return button

    def _on_search(self, text: str) -> None:
        self._show_tools()
        super()._on_search(text)

    def _set_collapsed(self, on: bool) -> None:
        if on:
            self.set_editing(False)
        super()._set_collapsed(on)
