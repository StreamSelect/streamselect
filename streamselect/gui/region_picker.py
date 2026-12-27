"""What's On's side list: go to a region, find one, or choose which are listed.

The Sports side list with regions in it. Collapsed, a strip of region codes still goes to
each. It only draws and reports clicks; ``epg_regions_mixin`` decides what is listed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPushButton

from streamselect.core.guide_shows import OTHER
from streamselect.gui import theme as _theme
from streamselect.gui.side_list import ALL_TICKED, NONE, PickerRow, PickingSideList, set_flag


@dataclass(frozen=True)
class Region:
    code: str
    name: str
    count: int = 0
    unit: str = "show"                    # what count counts
    tail: str = " on now"
    ticked: bool = True

    @property
    def says(self) -> str:
        return f"{self.name}, {self.count:,} {self.unit}{'' if self.count == 1 else 's'}{self.tail}"


class RegionPicker(PickingSideList):
    """Rows keyed ``("region", code)``."""

    LIST_NAME = "region list"
    FIND_TIP = "Find a region"
    LIST_MARGINS = (0, 0, 6, 0)
    STRIP_MARGINS = (0, 0, 4, 0)
    SEARCH_TEXT = "Find a region…"
    SEARCH_TIP = "Find a country, area or language by its name or code"
    EDIT_TIP = "Choose the regions the guide lists"
    ALL_TIP = "List every region"
    NONE_TIP = "Untick every region, then pick the ones you want"

    def show_regions(self, regions: list[Region]) -> None:
        rows = [PickerRow(("region", r.code), r.name, count=r.count,
                          tick=(ALL_TICKED if r.ticked else NONE) if self.editing else None,
                          dim=self.editing and not r.ticked,
                          tip="" if self.editing else f"Go to {r.says}") for r in regions]
        if not rows:
            words = "No region matches" if self.search.current_filter() else "Nothing listed"
            rows = [PickerRow(("more",), words, dim=True)]
        self._show_list(rows)
        self._show_strip({r.code: r for r in regions if r.ticked})
        self.set_current(self._current)

    def set_current(self, key: Optional[tuple]) -> None:
        """Highlight the region *key* names, and keep it in view."""
        self._current = key
        for k, row in self.rows.items():
            here = k == key and not self.editing
            if row.current != here:
                row.set_current(here)
                if here:
                    self._scroll.ensureWidgetVisible(row, 0, row.height())
        for code, button in self.strip_buttons.items():
            set_flag(button, "current", key == ("region", code))

    def _strip_button(self, region: Region) -> QPushButton:
        face = QLabel("Other" if region.code == OTHER else region.code)
        _theme.style(face, "TEXT_SM_MUTED")
        face.setText(face.fontMetrics().elidedText(face.text(), Qt.TextElideMode.ElideRight, 36))
        button = self._strip_tile(face, f"{region.count:,}", f"Go to {region.says}", f"Go to {region.name}")
        button.clicked.connect(lambda _c=False, c=region.code: self.nameClicked.emit(("region", c)))
        return button
