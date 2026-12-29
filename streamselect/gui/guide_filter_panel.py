"""What the guide's Filters button opens: a column of ticks per kind of filter.

It draws and reports ticks. What is ticked, and what that leaves, is the page's
(``epg_filters_mixin``).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Mapping

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from streamselect.gui import theme as _theme
from streamselect.gui.qt_text_utils import escape_mnemonic
from streamselect.gui.region_picker import RegionPicker
from streamselect.gui.scoped_filter_box import ScopedFilterBox
from streamselect.gui.tool_view import clear_layout

#: How many a column lists before "N more".
FEW = 9
_INDENT_PX = 18


@dataclass(frozen=True)
class Choice:
    """One line of a column. A choice *under* another is part of it."""

    value: str
    count: int
    under: str = ""


def in_families(counts: Mapping[str, int], family_of: Callable[[str], str]) -> list[Choice]:
    """*counts* most first, each kind of a thing listed under the thing ("Spanish
    (Mexico)" under Spanish). *counts* counts the thing with its kinds already."""
    kinds: dict[str, list[str]] = defaultdict(list)
    for value in counts:
        if family_of(value) != value:
            kinds[family_of(value)].append(value)

    def most_first(values):
        return sorted(values, key=lambda v: (-counts[v], v.casefold()))
    out = []
    for value in most_first(v for v in counts if family_of(v) == v):
        out.append(Choice(value, counts[value]))
        out += [Choice(v, counts[v], value) for v in most_first(kinds[value])]
    return out


class _Column(QWidget):
    """A kind's heading, a box to find one in when they are many, and the ticks."""

    ticked = pyqtSignal(str, bool)

    def __init__(self, title: str) -> None:
        super().__init__()
        self._all = False                         # "N more" was clicked
        self._choices: list[Choice] = []
        self.checks: dict[str, QCheckBox] = {}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        heading = QLabel(title)
        _theme.style(heading, "LABEL_MUTED")
        column.addWidget(heading)
        self.find = ScopedFilterBox(f"Find a {title.lower()}…", debounce_ms=0)
        self.find.filterChanged.connect(self._list)
        column.addWidget(self.find)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area, self._body = area, QWidget()
        self._rows = QVBoxLayout(self._body)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(3)
        area.setWidget(self._body)
        area.viewport().setAutoFillBackground(False)      # the panel's own colour, not a box in it
        self._body.setAutoFillBackground(False)
        column.addWidget(area, 1)
        self.more = RegionPicker._link("", "List them all")
        self.more.clicked.connect(self._list_all)
        column.addWidget(self.more, 0, Qt.AlignmentFlag.AlignLeft)

    def show_choices(self, choices: list[Choice], ticked: set[str]) -> None:
        self._all, self._choices = False, choices
        self.find.blockSignals(True)
        self.find.clear()
        self.find.blockSignals(False)
        self.find.setVisible(len(choices) > FEW)
        clear_layout(self._rows)
        self.checks = {}
        for choice in choices:
            line = QHBoxLayout()
            line.setContentsMargins(_INDENT_PX if choice.under else 0, 0, 0, 0)
            check = QCheckBox(escape_mnemonic(f"{choice.value}  ({choice.count:,})"))
            check.setToolTip(f"{choice.count:,} channel{'' if choice.count == 1 else 's'}")
            check.toggled.connect(lambda on, v=choice.value: self.ticked.emit(v, on))
            line.addWidget(check)
            holder = QWidget()
            holder.setLayout(line)
            self._rows.addWidget(holder)
            self.checks[choice.value] = check
        self._rows.addStretch(1)
        self.show_ticked(ticked)
        self._list()
        rows = [self.checks[c.value].parentWidget() for c in choices[:FEW]]
        self._area.setMinimumHeight(sum(r.sizeHint().height() + self._rows.spacing() for r in rows))
        self._area.setMinimumWidth(self._body.sizeHint().width() + self._area.verticalScrollBar().sizeHint().width())

    def show_ticked(self, ticked: set[str]) -> None:
        """Ticks as they are; what is part of something ticked is ticked with it."""
        for choice in self._choices:
            check, covered = self.checks[choice.value], choice.under in ticked
            check.blockSignals(True)
            check.setChecked(covered or choice.value in ticked)
            check.blockSignals(False)
            check.setEnabled(not covered)

    def _list_all(self) -> None:
        self._all = True
        self._list()

    def _list(self, *_args) -> None:
        typed = self.find.current_filter().casefold()
        for i, choice in enumerate(self._choices):
            shown = typed in choice.value.casefold() if typed else self._all or i < FEW
            self.checks[choice.value].parentWidget().setVisible(shown or self.checks[choice.value].isChecked())
        rest = sum(self.checks[c.value].parentWidget().isHidden() for c in self._choices)
        self.more.setText(f"{rest} more")
        self.more.setVisible(bool(rest) and not typed)


class GuideFilterPanel(QFrame):
    """See the module docstring. *kinds* is ``{kind: its heading}``."""

    ticked = pyqtSignal(str, str, bool)           # kind, value, on
    clearClicked = pyqtSignal()

    def __init__(self, kinds: Mapping[str, str], foot: QWidget, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("guideFilters")
        _theme.style_fn(self, lambda: (f"#guideFilters {{ background: {_theme.COLOR_BG_CARD};"
                                       f" border: 1px solid {_theme.COLOR_BORDER}; }}"))
        page = QVBoxLayout(self)
        page.setContentsMargins(16, 12, 16, 12)
        page.setSpacing(8)
        note = QLabel("Nothing ticked in a column means everything.")
        _theme.style(note, "TEXT_SM_MUTED")
        page.addWidget(note)
        across = QHBoxLayout()
        across.setSpacing(24)
        self.columns = {kind: _Column(title) for kind, title in kinds.items()}
        for kind, column in self.columns.items():
            column.ticked.connect(lambda value, on, k=kind: self.ticked.emit(k, value, on))
            across.addWidget(column)
        page.addLayout(across, 1)
        last = QHBoxLayout()
        last.addWidget(foot)
        last.addStretch(1)
        clear = RegionPicker._link("Clear all", "Untick everything")
        clear.clicked.connect(self.clearClicked)
        last.addWidget(clear)
        page.addLayout(last)

    def open_under(self, button: QWidget, choices: Mapping[str, list[Choice]], ticked: Mapping[str, set]) -> None:
        for kind, column in self.columns.items():
            column.show_choices(choices[kind], ticked[kind])
            column.setVisible(bool(choices[kind]))
        self.adjustSize()
        room = button.screen().availableGeometry()
        at = button.mapToGlobal(QPoint(0, button.height() + 2))
        self.move(max(room.left(), min(at.x(), room.right() - self.width())),
                  max(room.top(), min(at.y(), room.bottom() - self.height())))
        self.show()

    def show_ticked(self, ticked: Mapping[str, set]) -> None:
        for kind, column in self.columns.items():
            column.show_ticked(ticked[kind])
