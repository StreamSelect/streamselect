"""The side list beside a long page: rows to jump by, a find box, and a collapsed strip.

Built for Sports ("Switching sports", owner, 2026-12-25) and shared with Settings
("Settings side menu", owner, 2026-12-26). :class:`CollapsingSideList` owns the drawing,
the scrolling and the collapsing; a subclass supplies the tools above the rows and the
buttons of the strip. It is handed :class:`PickerRow` lists and only reports clicks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Hashable, Optional

from PyQt6.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget,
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

DONE_TIP = "Done: go back to the list"

NONE, SOME, ALL_TICKED = 0, 1, 2
_CHECK = {NONE: Qt.CheckState.Unchecked, SOME: Qt.CheckState.PartiallyChecked,
          ALL_TICKED: Qt.CheckState.Checked}


@dataclass(frozen=True)
class PickerRow:
    """One line of the list. ``key`` is ``("sport", s)``, ``("league", s, l)``,
    ``("quiet", s)``, ``("team", s, l, t)``, ``("game", s, l, id)``,
    ``("broadcast", s, l, title)`` or ``("more", s, l)``."""

    key: tuple
    text: str
    live: int = 0
    count: int = 0
    tick: Optional[int] = None        # NONE / SOME / ALL_TICKED; None = no tick box
    icon: str = ""
    level: int = 0
    arrow: Optional[str] = None       # "expand" / "collapse"; "" keeps its space; None = no space
    dim: bool = False
    note: str = ""                    # a muted word before the count
    tip: str = ""
    alerts_on: int = 0                # games under it, on now, with an alert set
    drag: bool = False                # has a handle to move it among its neighbours
    edit: str = ""                    # has a pencil that says this


def hand_over_focus(leaving: QWidget, to: QWidget, switch) -> None:
    """Run *switch*, which hides *leaving*. Focus inside it goes to *to*: left alone, Qt
    gives it to whatever comes next in the window, as if the user had gone there."""
    had = leaving.isAncestorOf(QApplication.focusWidget()) if QApplication.focusWidget() else False
    if had:
        QApplication.focusWidget().clearFocus()
    switch()
    if had:
        to.setFocus()


def alerts_words(n: int) -> str:
    return f"{n} with an alert on now" if n else ""


def set_flag(widget: QWidget, name: str, on: bool) -> None:
    """Set a style property and restyle, only when it changes."""
    value = "true" if on else "false"
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class _Row(QFrame):
    """One drawn :class:`PickerRow`: arrow, tick box, icon, name, count."""

    arrowClicked = pyqtSignal(tuple)
    nameClicked = pyqtSignal(tuple)
    ticked = pyqtSignal(tuple, bool)
    dragged = pyqtSignal(tuple, int)       # row key, where the pointer is (global y)
    dropped = pyqtSignal(tuple, int)
    editClicked = pyqtSignal(tuple)

    def __init__(self, spec: PickerRow) -> None:
        super().__init__()
        self.setObjectName("sideListRow")
        self.spec = spec
        self.current = False
        lay = self._lay = QHBoxLayout(self)
        lay.setContentsMargins(4 + INDENT * spec.level, 3, 6, 3)
        lay.setSpacing(5)
        self.arrow = self.box = self.chip = self.handle = None
        self._dragging = False
        if spec.drag:
            self.handle = QLabel()
            self.handle.setFixedWidth(12)
            _icon_utils.set_label_icon(self.handle, "drag_handle", 14)
            self.handle.setToolTip(f"Drag to move {spec.text}")
            self.handle.setCursor(Qt.CursorShape.SizeVerCursor)
            lay.addWidget(self.handle)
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
        lay.addWidget(self.name, 1)
        if spec.note:
            note = QLabel(spec.note)
            _theme.style(note, "TEXT_SM_MUTED")
            lay.addWidget(note)
        self.pencil = None
        if spec.edit:
            self.pencil = QPushButton()
            self.pencil.setFlat(True)
            self.pencil.setFixedWidth(22)
            self.pencil.setToolTip(spec.edit)
            self.pencil.setAccessibleName(spec.edit)
            _theme.style(self.pencil, "LINK_BTN_SM")
            _icon_utils.set_button_icon(self.pencil, "edit")
            self.pencil.clicked.connect(lambda: self.editClicked.emit(self.spec.key))
            lay.addWidget(self.pencil)
        if spec.key[0] != "more":
            cursor_affordance.set_clickable(self)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        _theme.style(self, "SIDE_LIST_ROW")
        self._fill(spec)

    @staticmethod
    def shape(spec: PickerRow) -> tuple:
        """What a drawn row cannot change in place."""
        return (spec.key, spec.text, spec.icon, spec.level, spec.arrow is None, spec.tick is None,
                spec.dim, spec.note, spec.drag, spec.edit)

    def set_current(self, on: bool) -> None:
        self.current = on
        set_flag(self, "current", on)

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
        set_flag(self, "alertOn", bool(spec.alerts_on))
        tip = " · ".join(t for t in (spec.tip, alerts_words(spec.alerts_on)) if t)
        self.setToolTip(tip)
        self.name.setToolTip(tip)            # MiddleElideLabel puts its own text there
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
        if self.handle is not None and event.position().x() <= self.handle.geometry().right() + 2:
            self._dragging = True
            return
        on_arrow = (self.arrow is not None and self.spec.arrow
                    and event.position().x() <= self.arrow.geometry().right() + 3)
        if self.spec.key[0] == "quiet" or on_arrow:
            self.arrowClicked.emit(self.spec.key)
        else:
            self.nameClicked.emit(self.spec.key)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self._dragging:
            self.dragged.emit(self.spec.key, event.globalPosition().toPoint().y())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self._dragging:
            self._dragging = False
            self.dropped.emit(self.spec.key, event.globalPosition().toPoint().y())


class CollapsingSideList(QWidget):
    """Rows under a find box, or a strip of buttons while collapsed.

    A subclass sets the words below, builds what sits above the rows
    (:meth:`_build_head`, which adds ``self.search`` and ``self.collapse_button``)
    and draws one strip button (:meth:`_strip_button`).
    """

    LIST_NAME = "list"                     # "Collapse the <LIST_NAME>"
    FIND_TIP = "Find"
    WIDTH = LIST_WIDTH
    LIST_MARGINS = STRIP_MARGINS = (0, 0, 0, 0)

    ticked = pyqtSignal(tuple, bool)       # row key, on
    nameClicked = pyqtSignal(tuple)        # row key: go to it
    arrowClicked = pyqtSignal(tuple)       # row key: open / close what is under it
    searchChanged = pyqtSignal(str)
    editClicked = pyqtSignal(tuple)        # row key: its pencil
    moved = pyqtSignal(list)               # a row and its neighbours, as keys in their new order
    collapsedChanged = pyqtSignal(bool)    # the USER collapsed or opened it (to remember)

    def __init__(self, collapsed: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._user_collapsed = collapsed
        self._narrow = False
        self._current: Optional[tuple] = None
        self._opened_narrow = False        # opened by hand in a narrow window: until it is wide again
        self._rows_at = 0
        self._drop_line: Optional[QFrame] = None
        self.rows: dict[tuple, _Row] = {}
        self.strip_buttons: dict[str, QPushButton] = {}
        self._strip_items: tuple = ()
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self._build_list())
        self._stack.addWidget(self._build_strip())
        self._apply_collapsed()

    # ── for the subclass ───────────────────────────────────────────────────

    def _build_head(self, col: QVBoxLayout) -> None:
        raise NotImplementedError

    def _strip_button(self, item: Hashable) -> QPushButton:
        raise NotImplementedError

    def _busy(self) -> bool:
        """In use, so a narrow window must not collapse it."""
        return bool(self.search.current_filter())

    def _strip_tile(self, face: QWidget, number: str, tip: str, name: str, *, live: bool = False,
                    alert: bool = False) -> QPushButton:
        """A strip button: *face* (an icon or a code) over a count. The subclass connects it."""
        button = QPushButton()
        button.setFixedSize(40, 44)
        set_flag(button, "current", False)            # set_current marks the one on screen
        set_flag(button, "alertOn", alert)
        _theme.style(button, "SIDE_LIST_STRIP_ITEM")
        button.setToolTip(tip)
        button.setAccessibleName(name)
        col = QVBoxLayout(button)
        col.setContentsMargins(0, 4, 0, 3)
        col.setSpacing(1)
        col.addWidget(face, 0, Qt.AlignmentFlag.AlignCenter)
        line = QWidget()
        h = QHBoxLayout(line)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        if live:
            mark = QLabel()
            _icon_utils.set_label_icon(mark, "live", 10)
            h.addWidget(mark)
        button.number = QLabel(number)
        _theme.style(button.number, "TEXT_SM_MUTED")
        h.addWidget(button.number)
        col.addWidget(line, 0, Qt.AlignmentFlag.AlignCenter)
        for w in (face, line):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        return button

    # ── building ───────────────────────────────────────────────────────────

    def _build_list(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(*self.LIST_MARGINS)
        col.setSpacing(2)
        self._build_head(col)
        self._scroll, self._rows_layout = self._scroller()
        col.addWidget(self._scroll, 1)
        return page

    def _make_search(self, placeholder: str, tip: str, debounce_ms: int) -> ScopedFilterBox:
        self.search = ScopedFilterBox(placeholder, debounce_ms=debounce_ms)
        self.search.setToolTip(tip)
        self.search.filterChanged.connect(self._on_search)
        return self.search

    def _search_line(self, placeholder: str, tip: str, debounce_ms: int) -> QHBoxLayout:
        """The collapse arrow, then the find box."""
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 6)
        line.setSpacing(4)
        line.addWidget(self._make_collapse_button())
        line.addWidget(self._make_search(placeholder, tip, debounce_ms), 1)
        return line

    def _make_collapse_button(self) -> QPushButton:
        words = f"Collapse the {self.LIST_NAME}"
        self.collapse_button = self._link("", words)
        self.collapse_button.setAccessibleName(words)
        _icon_utils.set_button_icon(self.collapse_button, "back")
        self.collapse_button.clicked.connect(lambda: self._set_collapsed(True))
        return self.collapse_button

    def _build_strip(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(*self.STRIP_MARGINS)
        col.setSpacing(6)
        self.open_button = self._strip_tool("expand", f"Expand the {self.LIST_NAME}")
        self.open_button.clicked.connect(lambda: self._set_collapsed(False))
        self.find_button = self._strip_tool("search", self.FIND_TIP)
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

    def _show_strip(self, items: dict[str, Hashable]) -> None:
        """Draw one button per item, only when an item changed."""
        if tuple(items.items()) == self._strip_items:
            return
        self._strip_items = tuple(items.items())
        self._empty(self._strip_layout)
        self.strip_buttons = {}
        for key, item in items.items():
            button = self.strip_buttons[key] = self._strip_button(item)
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
            row.dragged.connect(self._show_drop)
            row.dropped.connect(self._drop)
            row.editClicked.connect(self.editClicked)
            self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
        QTimer.singleShot(0, self._restore_rows_scroll)      # once the new rows are laid out

    # ── moving a row by its handle ─────────────────────────────────────────

    def _drop_place(self, key: tuple, y: int) -> tuple[list[tuple], int, int]:
        """``(its neighbours without it, the place among them, where to draw the line)`` for
        row *key* let go at global *y*. Its neighbours are the draggable rows under the same parent."""
        body = self._scroll.widget()
        y = body.mapFromGlobal(QPoint(0, y)).y()
        kin = [k for k, r in self.rows.items() if r.spec.drag and k[0] == key[0] and k[1:-1] == key[1:-1]]
        tops = [self.rows[k].geometry() for k in kin]
        at = next((i for i, g in enumerate(tops) if y < g.center().y()), len(kin))
        if at < len(kin):
            line = tops[at].top()
        else:                                    # after the last one and everything under it
            under = [r.geometry().bottom() for k, r in self.rows.items() if k[1:len(kin[-1])] == kin[-1][1:]]
            line = max(under) + 1
        others = [k for k in kin if k != key]
        return others, at - (key in kin[:at]), line

    def _show_drop(self, key: tuple, y: int) -> None:
        """A line where the row would go; the list scrolls when the pointer nears its edge."""
        body, port = self._scroll.widget(), self._scroll.viewport()
        if self._drop_line is None:
            self._drop_line = QFrame(body)
            _theme.style_fn(self._drop_line, lambda: f"background: {_theme.COLOR_ACCENT}; border: none;")
        _kin, _at, line = self._drop_place(key, y)
        self._drop_line.setGeometry(0, max(0, line - 1), body.width(), 2)
        self._drop_line.show()
        self._drop_line.raise_()
        here, step = port.mapFromGlobal(QPoint(0, y)).y(), self.rows[key].height()
        bar = self._scroll.verticalScrollBar()
        if here < step:
            bar.setValue(bar.value() - step // 2)
        elif here > port.height() - step:
            bar.setValue(bar.value() + step // 2)

    def _drop(self, key: tuple, y: int) -> None:
        if self._drop_line is not None:
            self._drop_line.hide()
        kin, at, _line = self._drop_place(key, y)
        order = [*kin[:at], key, *kin[at:]]
        if order != [k for k in self.rows if k in order]:
            self.moved.emit(order)

    def _restore_rows_scroll(self) -> None:
        self._scroll.verticalScrollBar().setValue(self._rows_at)

    @staticmethod
    def _empty(layout: QVBoxLayout) -> None:
        while layout.count() > 1:                  # the last item is the stretch
            w = layout.takeAt(0).widget()
            w.hide()
            w.deleteLater()

    def _on_search(self, text: str) -> None:
        self.searchChanged.emit(text)
        self._apply_collapsed()                    # a narrow window waits for the search to end

    # ── collapsing ─────────────────────────────────────────────────────────

    @property
    def collapsed(self) -> bool:
        return self._stack.currentIndex() == 1

    def set_narrow(self, narrow: bool) -> None:
        """The view got too narrow for the list beside its page, or wide enough again."""
        if narrow != self._narrow:
            self._narrow = narrow
            self._opened_narrow = False
            self._apply_collapsed()

    def _set_collapsed(self, on: bool) -> None:
        if on:
            self.search.clear()
        if self._narrow:
            self._opened_narrow = not on           # this window only, not remembered …
        changed = on != self._user_collapsed and not (self._narrow and on)
        if changed:
            self._user_collapsed = on
        hand_over_focus(self, self.open_button if on else self.collapse_button, self._apply_collapsed)
        if changed:
            self.collapsedChanged.emit(on)

    def _open_to_search(self) -> None:
        self._set_collapsed(False)
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _apply_collapsed(self) -> None:
        narrow = self._narrow and not self._opened_narrow and not self._busy()
        strip = self._user_collapsed or narrow
        self._stack.setCurrentIndex(1 if strip else 0)
        self.setFixedWidth(STRIP_WIDTH if strip else self.WIDTH)


class PickingSideList(CollapsingSideList):
    """A side list with an Edit mode: a click on a row goes to it, and Edit adds a tick
    box to every row to choose what is listed. Sports and the guide's On Now use it; a
    subclass sets the words."""

    SEARCH_TEXT = SEARCH_TIP = ""
    SEARCH_DEBOUNCE_MS = 0
    EDIT_TIP = ALL_TIP = NONE_TIP = ""

    editingChanged = pyqtSignal(bool)
    allClicked = pyqtSignal()
    noneClicked = pyqtSignal()

    def __init__(self, collapsed: bool = False, parent: Optional[QWidget] = None) -> None:
        self.editing = False
        super().__init__(collapsed, parent)

    def _build_head(self, col: QVBoxLayout) -> None:
        line = self._search_line(self.SEARCH_TEXT, self.SEARCH_TIP, self.SEARCH_DEBOUNCE_MS)
        self.edit_button = self._link("", self.EDIT_TIP)
        self.edit_button.setAccessibleName(self.EDIT_TIP)
        _icon_utils.set_button_icon(self.edit_button, "choose_listed")
        self.edit_button.clicked.connect(lambda: self.set_editing(not self.editing))
        line.addWidget(self.edit_button)
        col.addLayout(line)
        self.tools = QWidget()                  # there only while editing
        bar = QHBoxLayout(self.tools)
        bar.setContentsMargins(2, 0, 2, 4)
        bar.setSpacing(12)
        self.all_button = self._link("Select all", self.ALL_TIP)
        self.all_button.clicked.connect(self.allClicked)
        self.none_button = self._link("Select none", self.NONE_TIP)
        self.none_button.clicked.connect(self.noneClicked)
        self.done_button = self._link("Done", DONE_TIP)
        self.done_button.clicked.connect(self._done)
        bar.addWidget(self.all_button)
        bar.addWidget(self.none_button)
        bar.addStretch(1)
        bar.addWidget(self.done_button)
        self.tools.hide()
        col.addWidget(self.tools)

    def _done(self) -> None:
        hand_over_focus(self.tools, self.edit_button, lambda: self.set_editing(False))

    def _busy(self) -> bool:
        return super()._busy() or self.editing

    def set_editing(self, on: bool) -> None:
        """Edit (tick boxes on every row) or Done."""
        if on != self.editing:
            self.editing = on
            _theme.style(self.edit_button, "SEGMENTED_ACTIVE" if on else "LINK_BTN_SM")
            _icon_utils.set_button_icon(self.edit_button, "choose_listed")
            self.edit_button.setToolTip(DONE_TIP if on else self.EDIT_TIP)
            self.edit_button.setAccessibleName(DONE_TIP if on else self.EDIT_TIP)
            self._show_tools()
            self.editingChanged.emit(on)
            self._apply_collapsed()

    def _show_tools(self) -> None:
        self.tools.setVisible(self.editing)
        for w in (self.all_button, self.none_button):       # they are about the whole list
            w.setVisible(not self.search.current_filter())

    def _on_search(self, text: str) -> None:
        self._show_tools()
        super()._on_search(text)

    def _set_collapsed(self, on: bool) -> None:
        if on:
            self.set_editing(False)
        super()._set_collapsed(on)
