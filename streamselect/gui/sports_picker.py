"""The Sports view's side list: pick sports and leagues, search them, or collapse it.

Design "Switching sports", option B final (owner, 2026-12-25). A tick box adds or
removes a sport or league; a click on the NAME shows only that one, so flipping
between sports is one click. A search shows the path to every match and no tick
boxes. Collapsed, a strip of sport icons still switches sports.

This module only draws and reports clicks: it is handed :class:`PickerRow` and
:class:`StripItem` lists and knows nothing about games. What is listed, ticked or
found is decided in ``sports_view_picking.SportsPickingMixin``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget,
)

from streamselect.gui import cursor_affordance
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.chip_row import MiddleElideLabel, labeled_chip
from streamselect.gui.filter_group_row import _TriCheckbox
from streamselect.gui.scoped_filter_box import ScopedFilterBox

LIST_WIDTH = 250
STRIP_WIDTH = 58
#: One step of nesting (a league under its sport, a team under its league).
INDENT = 18
#: Wait for typing to pause: each search re-reads every listed game's channels.
SEARCH_DEBOUNCE_MS = 150

NONE, SOME, ALL_TICKED = 0, 1, 2
_CHECK = {NONE: Qt.CheckState.Unchecked, SOME: Qt.CheckState.PartiallyChecked,
          ALL_TICKED: Qt.CheckState.Checked}


@dataclass(frozen=True)
class PickerRow:
    """One line of the list. ``key`` is ``("sport", s)``, ``("league", s, l)``,
    ``("quiet", s)``, ``("team", s, l, t)`` or ``("more", s, l)``."""

    key: tuple
    text: str
    live: int = 0
    count: int = 0
    tick: Optional[int] = None        # NONE / SOME / ALL_TICKED; None = no tick box
    icon: str = ""
    level: int = 0
    arrow: Optional[str] = None       # "expand" / "collapse"; "" keeps its space; None = no space
    dim: bool = False
    picked: bool = False
    tip: str = ""


@dataclass(frozen=True)
class StripItem:
    sport: str
    label: str
    live: int
    count: int
    shown: bool


class _Row(QFrame):
    """One drawn :class:`PickerRow`: arrow, tick box, icon, name, count."""

    arrowClicked = pyqtSignal(tuple)
    nameClicked = pyqtSignal(tuple)
    ticked = pyqtSignal(tuple, bool)

    def __init__(self, spec: PickerRow) -> None:
        super().__init__()
        self.setObjectName("sectionHeader")
        self.spec = spec
        lay = self._lay = QHBoxLayout(self)
        lay.setContentsMargins(6 + INDENT * spec.level, 3, 6, 3)
        lay.setSpacing(6)
        self.arrow = self.box = self.chip = None
        if spec.arrow is not None:
            self.arrow = QLabel()
            self.arrow.setFixedWidth(14)
            lay.addWidget(self.arrow)
        if spec.tick is not None:
            self.box = _TriCheckbox()
            self.box.stateChanged.connect(self._on_box)
            lay.addWidget(self.box)
        if spec.icon:
            glyph = QLabel()
            _icon_utils.set_label_icon(glyph, spec.icon, 16)
            lay.addWidget(glyph)
        self.name = MiddleElideLabel(spec.text, color_token="COLOR_MUTED_2" if spec.dim else "COLOR_TEXT")
        self.name.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        _theme.style(self.name, "TEXT_SM_MUTED" if spec.dim else "TEXT_MD")
        lay.addWidget(self.name)
        lay.addStretch(1)
        if spec.key[0] != "more":
            cursor_affordance.set_clickable(self)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        if spec.picked:
            _theme.style(self, "SECTION_HEADER_TINT")
        self._fill(spec)

    @staticmethod
    def shape(spec: PickerRow) -> tuple:
        """What a drawn row cannot change in place."""
        return (spec.key, spec.text, spec.icon, spec.level, spec.arrow is None, spec.tick is None,
                spec.dim, spec.picked)

    def update_to(self, spec: PickerRow) -> None:
        if spec != self.spec:
            self._fill(spec)

    def _fill(self, spec: PickerRow) -> None:
        self.spec = spec
        self._told: Optional[bool] = None    # the tick last reported since this was drawn
        if self.arrow is not None and spec.arrow:
            _icon_utils.set_label_icon(self.arrow, spec.arrow, 12)
            self.arrow.setToolTip(f"{'Expand' if spec.arrow == 'expand' else 'Collapse'} {spec.text}")
        if self.box is not None:
            self.box.blockSignals(True)
            self.box.setCheckState(_CHECK[spec.tick])
            self.box.blockSignals(False)
            self.box.setToolTip(f"{'Hide' if spec.tick == ALL_TICKED else 'Show'} {spec.text}")
            self.box.setAccessibleName(spec.text)
        self.setToolTip(spec.tip)
        self.name.setToolTip(spec.tip)       # MiddleElideLabel puts its own text there
        if self.chip is not None:
            self._lay.removeWidget(self.chip)
            self.chip.hide()
            self.chip.deleteLater()
            self.chip = None
        if spec.count:
            self.chip = labeled_chip(str(spec.count), spec.live, "live")
            self._lay.addWidget(self.chip)

    def _on_box(self, _state) -> None:
        on = self.box.checkState() != Qt.CheckState.Unchecked
        if on != self._told:                 # _TriCheckbox reports one click twice
            self._told = on
            self.ticked.emit(self.spec.key, on)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        event.accept()
        if event.button() != Qt.MouseButton.LeftButton or self.spec.key[0] == "more":
            return
        on_arrow = (self.arrow is not None and self.spec.arrow
                    and event.position().x() <= self.arrow.geometry().right() + 3)
        if self.spec.key[0] == "quiet" or on_arrow:
            self.arrowClicked.emit(self.spec.key)
        else:
            self.nameClicked.emit(self.spec.key)


class SportsPicker(QWidget):
    """The side list and its collapsed strip; see the module docstring."""

    ticked = pyqtSignal(tuple, bool)       # row key, on
    nameClicked = pyqtSignal(tuple)        # row key: show only this (or narrow a search to it)
    arrowClicked = pyqtSignal(tuple)       # row key: open / close what is under it
    allClicked = pyqtSignal()
    noneClicked = pyqtSignal()
    searchChanged = pyqtSignal(str)
    collapsedChanged = pyqtSignal(bool)    # the USER collapsed or opened it (to remember)

    def __init__(self, collapsed: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._user_collapsed = collapsed
        self._narrow = False
        self._opened_narrow = False        # opened by hand in a narrow window: until it is wide again
        self.rows: dict[tuple, _Row] = {}
        self.strip_buttons: dict[str, QPushButton] = {}
        self._strip_items: tuple = ()
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self._build_list())
        self._stack.addWidget(self._build_strip())
        self._apply_collapsed()

    # ── building ───────────────────────────────────────────────────────────

    def _build_list(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(12, 12, 6, 10)
        col.setSpacing(2)
        self.search = ScopedFilterBox("Search sports…", debounce_ms=SEARCH_DEBOUNCE_MS)
        self.search.setToolTip("Find a sport, league, team, broadcast or channel in every sport, ticked or not")
        self.search.filterChanged.connect(self._on_search)
        col.addWidget(self.search)
        bar = QHBoxLayout()
        bar.setContentsMargins(2, 4, 2, 4)
        bar.setSpacing(12)
        self.all_button = self._link("Select all", "Show every sport and league")
        self.all_button.clicked.connect(self.allClicked)
        self.none_button = self._link("Select none", "Untick everything, then pick what you want")
        self.none_button.clicked.connect(self.noneClicked)
        self.searching_label = QLabel("Searching every sport")
        _theme.style(self.searching_label, "TEXT_SM_MUTED")
        self.searching_label.hide()
        self.collapse_button = self._link("", "Collapse the sports list")
        self.collapse_button.setAccessibleName("Collapse the sports list")
        _icon_utils.set_button_icon(self.collapse_button, "back")
        self.collapse_button.clicked.connect(lambda: self._set_collapsed(True))
        for w in (self.all_button, self.none_button, self.searching_label):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.collapse_button)
        col.addLayout(bar)
        self._scroll, self._rows_layout = self._scroller()
        col.addWidget(self._scroll, 1)
        return page

    def _build_strip(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(10, 12, 4, 10)
        col.setSpacing(6)
        self.open_button = self._strip_tool("expand", "Expand the sports list")
        self.open_button.clicked.connect(lambda: self._set_collapsed(False))
        self.find_button = self._strip_tool("search", "Search every sport")
        self.find_button.clicked.connect(self._open_to_search)
        col.addWidget(self.open_button)
        col.addWidget(self.find_button)
        scroll, self._strip_layout = self._scroller()
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)   # no room; the wheel scrolls
        self._strip_layout.setSpacing(6)
        col.addWidget(scroll, 1)
        return page

    @staticmethod
    def _scroller() -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addStretch(1)
        return scroll, lay

    @staticmethod
    def _link(text: str, tip: str) -> QPushButton:
        button = QPushButton(text)
        button.setFlat(True)
        button.setToolTip(tip)
        _theme.style(button, "LINK_BTN_SM")
        return button

    @staticmethod
    def _strip_tool(icon: str, tip: str) -> QPushButton:
        button = QPushButton()
        button.setFixedSize(40, 30)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        _theme.style(button, "SEGMENTED_INACTIVE")
        _icon_utils.set_button_icon(button, icon)
        return button

    # ── content ────────────────────────────────────────────────────────────

    def show_rows(self, rows: list[PickerRow], strip: list[StripItem]) -> None:
        """Draw *rows* and *strip*. The view redraws every minute, so rows that only
        changed their numbers or tick are updated in place and keep focus and scroll."""
        self._show_list(rows)
        if tuple(strip) != self._strip_items:
            self._strip_items = tuple(strip)
            self._empty(self._strip_layout)
            self.strip_buttons = {}
            for item in strip:
                button = self.strip_buttons[item.sport] = self._strip_button(item)
                self._strip_layout.insertWidget(self._strip_layout.count() - 1, button)

    def _show_list(self, rows: list[PickerRow]) -> None:
        if [_Row.shape(r.spec) for r in self.rows.values()] == [_Row.shape(r) for r in rows]:
            for spec in rows:
                self.rows[spec.key].update_to(spec)
            return
        self._rows_at = self._scroll.verticalScrollBar().value()
        self._empty(self._rows_layout)
        self.rows = {}
        for spec in rows:
            row = self.rows[spec.key] = _Row(spec)
            row.ticked.connect(self.ticked)
            row.nameClicked.connect(self.nameClicked)
            row.arrowClicked.connect(self.arrowClicked)
            self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
        QTimer.singleShot(0, self._restore_rows_scroll)      # once the new rows are laid out

    def _restore_rows_scroll(self) -> None:
        self._scroll.verticalScrollBar().setValue(self._rows_at)

    @staticmethod
    def _empty(layout: QVBoxLayout) -> None:
        while layout.count() > 1:                  # the last item is the stretch
            w = layout.takeAt(0).widget()
            w.hide()
            w.deleteLater()

    def _strip_button(self, item: StripItem) -> QPushButton:
        button = QPushButton()
        button.setFixedSize(40, 44)
        _theme.style(button, "SEGMENTED_ACTIVE" if item.shown else "SEGMENTED_INACTIVE")
        listed = f"{item.count} listed" + (f", {item.live} on now" if item.live else "")
        button.setToolTip(f"Show only {item.label} ({listed})")
        button.setAccessibleName(f"Show only {item.label}")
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
        for w in (self.all_button, self.none_button):
            w.setVisible(not text)
        self.searching_label.setVisible(bool(text))
        self.searchChanged.emit(text)
        self._apply_collapsed()                    # a narrow window waits for the search to end

    # ── collapsing ─────────────────────────────────────────────────────────

    @property
    def collapsed(self) -> bool:
        return self._stack.currentIndex() == 1

    def set_narrow(self, narrow: bool) -> None:
        """The view got too narrow for the list beside the games, or wide enough again."""
        if narrow != self._narrow:
            self._narrow = narrow
            self._opened_narrow = False
            self._apply_collapsed()

    def _set_collapsed(self, on: bool) -> None:
        if on:
            self.search.clear()                    # never a search still narrowing the games, unseen
        if self._narrow:
            self._opened_narrow = not on           # this window only, not remembered …
        if on != self._user_collapsed and not (self._narrow and on):
            self._user_collapsed = on
            self.collapsedChanged.emit(on)
        self._apply_collapsed()

    def _open_to_search(self) -> None:
        self._set_collapsed(False)
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _apply_collapsed(self) -> None:
        narrow = self._narrow and not self._opened_narrow and not self.search.current_filter()
        strip = self._user_collapsed or narrow
        self._stack.setCurrentIndex(1 if strip else 0)
        self.setFixedWidth(STRIP_WIDTH if strip else LIST_WIDTH)
