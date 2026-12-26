"""The menu of a page made of sections: jump to a section or a group inside it.

"Settings side menu" (owner, 2026-12-26): sections with icons, each opening to its
groups; while finding, only what matches, already open, with counts; collapsed, a strip
of icons. It draws :class:`MenuSection` lists and reports clicks; what is on the page is
:class:`~streamselect.gui.three_panel_section_nav.ThreePanelSectionNav`'s business.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.side_list import INDENT, LIST_WIDTH, CollapsingSideList, PickerRow, set_flag

#: The groups' names line up a little right of their section's name.
_GROUP_LEVEL = 3
#: Beside a row's name: the margins, a two-digit match count, and a scroll bar.
_ROW_EXTRAS = 76


@dataclass(frozen=True)
class MenuSection:
    """One section: its index, id, name, icon role, and its groups' names in page order."""

    index: int
    sid: str
    label: str
    icon: str
    groups: tuple[str, ...] = ()


class SectionMenu(CollapsingSideList):
    """Rows keyed ``("section", index)`` and ``("group", index, name)``."""

    LIST_NAME = "settings menu"
    FIND_TIP = "Find a setting"
    LIST_MARGINS = (6, 0, 6, 0)
    STRIP_MARGINS = (6, 0, 6, 0)

    def __init__(self, collapsed: bool = False, opened: Optional[list[str]] = None) -> None:
        self.opened: set[str] = set(opened or ())      # ids of the sections showing their groups
        self._sections: list[MenuSection] = []
        self._matches: Optional[dict[tuple[int, str], int]] = None
        self._shut: set[int] = set()                   # results the user closed during this search
        self._strip_lit: Optional[str] = None          # the strip button highlighted now
        super().__init__(collapsed)
        self._strip_layout.setContentsMargins(0, 6, 0, 0)      # apart from the two tools above
        self.arrowClicked.connect(self._on_arrow)

    def _build_head(self, col: QVBoxLayout) -> None:
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 6)
        line.setSpacing(6)
        line.addWidget(self._make_search("Find a setting…", "Find a setting by its name or what it does.", 200), 1)
        line.addWidget(self._make_collapse_button())
        col.addLayout(line)

    # ── content ────────────────────────────────────────────────────────────

    def set_sections(self, sections: list[MenuSection]) -> None:
        self._sections = list(sections)
        self._fit_width()
        self._draw()

    def _fit_width(self) -> None:
        """Wide enough for the longest name whole, with a match count beside it."""
        metrics = self.fontMetrics()
        group = max((metrics.horizontalAdvance(g) for s in self._sections for g in s.groups), default=0)
        name = max((metrics.horizontalAdvance(s.label) for s in self._sections), default=0)
        widest = max(group + INDENT * _GROUP_LEVEL, name + 2 * INDENT + 4)      # arrow and icon
        self.WIDTH = max(LIST_WIDTH, widest + _ROW_EXTRAS)
        self._apply_collapsed()

    def set_matches(self, matches: Optional[dict[tuple[int, str], int]]) -> None:
        """Show only what *matches* names (``(section, group) -> count``), or all for None."""
        self._matches = matches
        self._shut = set()
        self._draw()

    def _draw(self) -> None:
        rows: list[PickerRow] = []
        for s in self._sections:
            found = self._found(s)
            if found is not None and not found:
                continue
            names = s.groups if found is None else tuple(g for g in found if g)
            if names == (s.label,):
                names = ()                             # the group only repeats the section's name
            opened = s.sid in self.opened if found is None else s.index not in self._shut
            rows.append(PickerRow(("section", s.index), s.label, icon=s.icon,
                                  arrow=("collapse" if opened else "expand") if names else "",
                                  count=sum((found or {}).values()), tip=f"Go to {s.label}"))
            if opened:
                rows += [PickerRow(("group", s.index, g), g, level=_GROUP_LEVEL,
                                   count=(found or {}).get(g, 0), tip=f"Go to {s.label}, {g}") for g in names]
        if not rows and self._sections:
            rows.append(PickerRow(("more",), "No setting matches", dim=True))
        self._show_list(rows)
        before = self.strip_buttons
        self._show_strip({s.sid: s for s in self._sections})
        if self.strip_buttons is not before:
            self._strip_lit = None                     # drawn anew, none highlighted
        self.set_current(self._current)

    def _found(self, s: MenuSection) -> Optional[dict[str, int]]:
        if self._matches is None:
            return None
        return {g: n for (i, g), n in self._matches.items() if i == s.index}

    def set_current(self, key: Optional[tuple]) -> None:
        """Highlight the row for *key*, or its section's while its groups are closed."""
        self._current = key
        at = None
        if key is not None:
            at = key if key in self.rows else ("section", key[1])
        for k, row in self.rows.items():
            if row.current != (k == at):               # untouched rows cost nothing while scrolling
                row.set_current(k == at)
        sid = self._sections[key[1]].sid if key is not None and key[1] < len(self._sections) else None
        if sid != self._strip_lit:
            for one in (self._strip_lit, sid):
                if one in self.strip_buttons:
                    set_flag(self.strip_buttons[one], "current", one == sid)
            self._strip_lit = sid
        if at in self.rows:
            self._scroll.ensureWidgetVisible(self.rows[at], 0, 4)

    def _on_arrow(self, key: tuple) -> None:
        s = self._sections[key[1]]
        if self._matches is not None:
            self._shut ^= {s.index}
        else:
            self.opened ^= {s.sid}
        self._draw()

    def _strip_button(self, item: MenuSection) -> QPushButton:
        button = QPushButton()
        button.setFixedSize(40, 34)
        button.setToolTip(f"Go to {item.label}")
        button.setAccessibleName(f"Go to {item.label}")
        set_flag(button, "current", False)
        _theme.style(button, "SIDE_LIST_STRIP_ITEM")
        _icon_utils.set_button_icon(button, item.icon)
        button.clicked.connect(lambda _c=False, i=item.index: self.nameClicked.emit(("section", i)))
        return button

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        """Up and Down walk the rows (from the find box too, which leaves them alone)."""
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(event.key())
        keys = [k for k in self.rows if k[0] != "more"]
        if step is None or not keys or self.collapsed:
            super().keyPressEvent(event)
            return
        now = next((i for i, k in enumerate(keys) if self.rows[k].current), None)
        to = 0 if now is None else now + step
        if 0 <= to < len(keys):
            self.nameClicked.emit(keys[to])
