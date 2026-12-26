"""Side menu / one long page of sections / explanations column.

A dialog-agnostic composite: a :class:`~streamselect.gui.section_menu.SectionMenu` on
the left, every section's page under its heading in ONE scroll area in the middle, and a
help ``QTextBrowser`` on the right. The menu jumps around the page and follows it; both
side columns collapse ("Settings side menu", owner, 2026-12-26). Built for
:class:`~streamselect.gui.settings_dialog.SettingsDialog`; it knows nothing about Config
or any Settings content. What the help panel SAYS is the host's business: it fills
``help_panel`` when ``pageShown`` fires.

A section is addressed by its INDEX (the order it was added); a group inside it by the
title of its group box.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, QObject, QPoint, QSize, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QFrame, QGroupBox, QHBoxLayout, QLabel, QScrollArea,
    QScrollBar, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget,
)

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.section_menu import MenuSection, SectionMenu
from streamselect.gui.side_list import CollapsingSideList, hand_over_focus

#: Width of the help column: wide enough for one setting's explanation to read as a
#: paragraph rather than a ribbon (owner, 2026-11-22: Q6 of the Settings redesign).
HELP_WIDTH = 280
#: What it takes while collapsed: one button.
HELP_STRIP_WIDTH = 52
#: While scrolling, the highlight catches up this often; the scrolling itself never waits.
FOLLOW_EVERY_MS = 60
#: How far under the top edge a heading still counts as the one you are at.
_READING_LINE = 24


class _WheelToPage(QObject):
    """The wheel scrolls the page, never a value under the pointer: on one long page a
    list or number box is always about to pass under it, and would change unnoticed."""

    def __init__(self, scroll: QScrollArea) -> None:
        super().__init__(scroll)
        self._scroll = scroll

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt override)
        if event.type() == QEvent.Type.Wheel:
            QApplication.sendEvent(self._scroll.viewport(), event)
            return True
        return False


class ThreePanelSectionNav(QWidget):
    """Call :meth:`add_section` in display order, :meth:`refresh_menu`, then :meth:`set_current_row`.

    Signals:
        sectionChanged(int): the section you are at changed (its index).
        pageShown(int): the same, and also after a restore; the host refreshes
            ``help_panel`` from here.
        groupShown(int, str): the group you are at ("" = the section's top).
        findTextChanged(str): the find box's text, debounced.
        layoutChanged(): a side column was collapsed or expanded by the user, or a
            section's groups were.
    """

    sectionChanged = pyqtSignal(int)
    pageShown = pyqtSignal(int)
    groupShown = pyqtSignal(int, str)
    findTextChanged = pyqtSignal(str)
    layoutChanged = pyqtSignal()

    def __init__(self, parent: QWidget | None = None, *, menu_collapsed: bool = False,
                 menu_opened: Optional[list[str]] = None, help_collapsed: bool = False):
        super().__init__(parent)
        self._ids: list[str] = []
        self._labels: list[str] = []
        self._icons: list[str] = []
        self._pages: list[QWidget] = []
        self._holders: list[QWidget] = []        # a section's heading and page
        self._at: Optional[tuple[int, str]] = None

        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self.menu = SectionMenu(menu_collapsed, menu_opened)
        self.find_box = self.menu.search
        self.menu.searchChanged.connect(self.findTextChanged)
        self.menu.nameClicked.connect(lambda key: self.go_to(key[1], key[2] if key[0] == "group" else ""))
        self.menu.arrowClicked.connect(lambda _key: self.layoutChanged.emit())
        self.menu.collapsedChanged.connect(lambda _on: self.layoutChanged.emit())
        self.nav_column = QFrame()
        self.nav_column.setObjectName("navColumn")
        _theme.style_fn(self.nav_column, lambda: "QFrame#navColumn { border: none; border-right: 1px solid "
                        f"{_theme.COLOR_LINE}; }}")
        col = QVBoxLayout(self.nav_column)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.menu)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._wheel = _WheelToPage(self.scroll)
        self._body = QWidget()
        self._column = QVBoxLayout(self._body)
        self._column.setContentsMargins(6, 0, 10, 10)
        self._column.setSpacing(6)
        self._column.addStretch(1)
        self.scroll.setWidget(self._body)
        # Only the user's own scrolling moves the highlight; a jump sets it itself, and
        # near the end of the page the section jumped to cannot reach the top.
        self._follow = QTimer(self)
        self._follow.setSingleShot(True)
        self._follow.timeout.connect(self._follow_page)
        self._places: list[tuple[int, int, str]] = []     # (y, section, group), down the page
        self._places_for: Optional[QSize] = None          # the page size they were read at
        self._place = QTimer(self)               # the first scroll, once there are positions
        self._place.setSingleShot(True)
        self._place.timeout.connect(self._scroll_to_mark)
        self.scroll.verticalScrollBar().actionTriggered.connect(self._on_user_scroll)

        layout.addWidget(self.nav_column)
        layout.addWidget(self.scroll, 1)
        layout.addWidget(self._build_help(help_collapsed))

    def _build_help(self, collapsed: bool) -> QWidget:
        self.help_column = QFrame()
        self.help_column.setObjectName("helpColumn")
        _theme.style_fn(self.help_column, lambda: "QFrame#helpColumn { border: none; border-left: 1px solid "
                        f"{_theme.COLOR_LINE}; }}")
        col = QVBoxLayout(self.help_column)
        col.setContentsMargins(6, 0, 0, 0)
        col.setSpacing(2)
        self._help_open = QWidget()
        inner = QVBoxLayout(self._help_open)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(2)
        head = QHBoxLayout()
        head.setContentsMargins(10, 4, 6, 0)
        title = QLabel("Explanations")
        _theme.style(title, "TEXT_SM_MUTED")
        words = "Collapse the explanations; hover a setting to read about it"
        self.help_collapse = CollapsingSideList._link("", words)
        self.help_collapse.setAccessibleName(words)
        _icon_utils.set_button_icon(self.help_collapse, "collapse_right")
        self.help_collapse.clicked.connect(lambda: self._set_help_collapsed(True))
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.help_collapse)
        inner.addLayout(head)
        self.help_panel = QTextBrowser()
        self.help_panel.setOpenLinks(False)
        self.help_panel.setReadOnly(True)
        self.help_panel.setToolTip("What the settings in this section do.")
        _theme.style_fn(self.help_panel, lambda: "QTextBrowser { border: none; background: transparent;"
                        f" color: {_theme.COLOR_TEXT}; font-size: {_theme.FONT_MD}; padding: 4px 10px; }}")
        inner.addWidget(self.help_panel, 1)
        col.addWidget(self._help_open, 1)
        self.help_expand = CollapsingSideList._strip_tool("info", "Expand the explanations")
        self.help_expand.clicked.connect(lambda: self._set_help_collapsed(False))
        col.addWidget(self.help_expand, 0, Qt.AlignmentFlag.AlignTop)
        self.help_collapsed = collapsed
        self._show_help_column()
        return self.help_column

    def _set_help_collapsed(self, on: bool) -> None:
        self.help_collapsed = on
        hand_over_focus(self.help_column, self.help_expand if on else self.help_collapse,
                        self._show_help_column)
        self.layoutChanged.emit()

    def _show_help_column(self) -> None:
        self._help_open.setVisible(not self.help_collapsed)
        self.help_expand.setVisible(self.help_collapsed)
        self.help_column.setFixedWidth(HELP_STRIP_WIDTH if self.help_collapsed else HELP_WIDTH)

    def needed_width(self) -> int:
        """The narrowest this can be without the page scrolling sideways."""
        bar = self.style().pixelMetric(self.style().PixelMetric.PM_ScrollBarExtent)
        return (self.menu.width() + 1 + self._body.minimumSizeHint().width() + bar
                + self.help_column.width())

    # ── sections ───────────────────────────────────────────────────────────

    def add_section(self, section_id: str, label: str, page: QWidget, icon: str = "") -> None:
        """Append *page* under a heading named *label*. :meth:`refresh_menu` once all are in."""
        holder = QWidget()
        v = QVBoxLayout(holder)
        v.setContentsMargins(0, 0, 0, 6)
        v.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(4, 8, 8, 2)
        head.setSpacing(8)
        if icon:
            glyph = QLabel()
            _icon_utils.set_label_icon(glyph, icon, 18)
            head.addWidget(glyph)
        name = QLabel(label)
        _theme.style(name, "PANEL_HEADLINE")
        head.addWidget(name)
        line = QWidget()
        line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        line.setFixedHeight(1)
        _theme.style(line, "FOOTER_DIVIDER")
        head.addWidget(line, 1)
        v.addLayout(head)
        page.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        v.addWidget(page)
        holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._column.insertWidget(self._column.count() - 1, holder)
        for w in page.findChildren(QWidget):
            if isinstance(w, (QComboBox, QAbstractSpinBox)) or (
                    isinstance(w, QAbstractSlider) and not isinstance(w, QScrollBar)):
                w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)     # WheelFocus would take the focus
                w.installEventFilter(self._wheel)
        self._ids.append(section_id)
        self._labels.append(label)
        self._icons.append(icon)
        self._pages.append(page)
        self._holders.append(holder)

    def refresh_menu(self) -> None:
        self.menu.set_sections([
            MenuSection(i, sid, self._labels[i], self._icons[i], tuple(b.title() for b in self._groups(i)))
            for i, sid in enumerate(self._ids)])

    def _groups(self, index: int) -> list[QGroupBox]:
        """The titled group boxes shown in section *index*, in page order."""
        page = self._pages[index]
        return [b for b in page.findChildren(QGroupBox) if b.title() and b.isVisibleTo(page)]

    def count(self) -> int:
        return len(self._ids)

    def section_id(self, index: int) -> str:
        return self._ids[index]

    def index_of(self, section_id: str) -> int:
        """The index of *section_id*, or -1."""
        return self._ids.index(section_id) if section_id in self._ids else -1

    def page(self, index: int) -> QWidget:
        return self._pages[index]

    def label(self, index: int) -> str:
        return self._labels[index]

    def section_holding(self, widget: QWidget) -> int:
        """The index of the section *widget* is in, or -1."""
        return next((i for i, p in enumerate(self._pages) if p.isAncestorOf(widget)), -1)

    # ── where you are ──────────────────────────────────────────────────────

    def current_row(self) -> int:
        """The index of the section you are at, or -1."""
        return self._at[0] if self._at is not None else -1

    def current_group(self) -> str:
        return self._at[1] if self._at is not None else ""

    def set_current_row(self, index: int, *, block_signal: bool = False) -> None:
        """Go to the top of section *index*. ``block_signal=True`` (a restore from
        config) does not fire ``sectionChanged``; the menu and help still follow."""
        self.go_to(index, block_signal=block_signal)

    def go_to(self, index: int, group: str = "", *, block_signal: bool = False) -> None:
        """Scroll to a section's heading, or to one group in it."""
        if not 0 <= index < self.count():
            return
        self.mark(index, group, block_signal=block_signal)
        self._scroll_to_mark()

    def mark(self, index: int, group: str = "", *, block_signal: bool = False) -> None:
        """You are at this section and group: move the highlight, without scrolling."""
        before, self._at = self._at, (index, group)
        self.menu.set_current(("group", index, group) if group else ("section", index))
        if before is None or before[0] != index:
            self.pageShown.emit(index)
            if not block_signal:
                self.sectionChanged.emit(index)
        if before != self._at:
            self.groupShown.emit(index, group)

    def _scroll_to_mark(self) -> None:
        if self._at is None:
            return
        index, group = self._at
        box = next((b for b in self._pages[index].findChildren(QGroupBox) if b.title() == group),
                   None) if group else None
        if box is not None and not box.isVisibleTo(self._pages[index]):
            self.reveal(index, box.findChild(QAbstractSpinBox))
            box = box if box.isVisibleTo(self._pages[index]) else None
        self.settle_layout()
        self.scroll.verticalScrollBar().setValue(self._y(box or self._holders[index]))

    def reveal(self, index: int, control: Optional[QWidget]) -> None:
        """A control inside a closed box: ask what holds it to open it, up to its page
        (only some boxes and pages can)."""
        holder = control
        while holder is not None:
            opener = getattr(holder, "reveal_setting", None)
            if opener is not None:
                opener(control)
            if holder is self._pages[index]:
                return
            holder = holder.parentWidget()

    def scroll_to_widget(self, widget: QWidget) -> None:
        """Bring *widget* into view with room around it, and stay there."""
        self._place.stop()
        self.settle_layout()
        self.scroll.ensureWidgetVisible(widget, 0, 80)

    def settle_layout(self) -> None:
        """Lay the page out now, so positions read next are the drawn ones."""
        for w in (*self._pages, *self._holders, self._body):
            if w.layout() is not None:
                w.layout().activate()

    def _y(self, widget: QWidget) -> int:
        return widget.mapTo(self._body, QPoint(0, 0)).y()

    def _on_user_scroll(self, _action: int) -> None:
        if not self._follow.isActive():
            self._follow.start(FOLLOW_EVERY_MS)

    def _read_places(self) -> list[tuple[int, int, str]]:
        """Where every section and group starts, read once per page size: this runs while
        scrolling, and each question to Qt can wait on a busy background thread."""
        size = self._body.size()
        if size != self._places_for:
            self._places_for = size
            self._places = []
            for i, holder in enumerate(self._holders):
                self._places.append((self._y(holder), i, ""))
                self._places += [(self._y(b), i, b.title()) for b in self._groups(i)]
            self._places.sort(key=lambda place: place[0])
        return self._places

    def _follow_page(self) -> None:
        """The user scrolled: highlight the section and group at the top of the view.

        Over the last screenful the line that counts moves down with the page, so the
        final sections, which cannot reach the top, still get their turn.
        """
        bar = self.scroll.verticalScrollBar()
        value = bar.value()
        line = value + _READING_LINE + max(0, value - (bar.maximum() - bar.pageStep()))
        index, group = next(((i, g) for y, i, g in reversed(self._read_places()) if y <= line), (0, ""))
        if self._at != (index, group):
            self.mark(index, group)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().showEvent(event)
        self._place.start(0)

    def select_by_label(self, label_substring: str) -> bool:
        """Go to the first section whose label contains *label_substring*
        (case-insensitive). Returns True if there is one."""
        want = label_substring.strip().lower()
        for index in range(self.count()):
            if want in self.label(index).lower():
                self.set_current_row(index)
                return True
        return False

    def set_matches(self, matches: Optional[dict[tuple[int, str], int]]) -> None:
        """The menu shows only these ``(section, group) -> count``; ``None`` shows all."""
        self.menu.set_matches(matches)
