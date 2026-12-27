"""On Now by region: the side list, which regions are open, and which are listed.

``_EpgRegionsMixin`` is mixed into ``EpgView`` beside ``_EpgOnNowMixin``, which draws the
shows. A region you untick here is hidden from the whole guide (``core/guide_hidden``).
"""

from __future__ import annotations

from collections import defaultdict

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMenu, QPushButton

from streamselect.core.guide_hidden import GuideHidden
from streamselect.core.guide_shows import OTHER, show_key
from streamselect.core.region_codes import one_code_per_place
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui.details_versions import resolve_category_name
from streamselect.gui.epg_hidden_mixin import _EpgHiddenMixin
from streamselect.gui.region_picker import Region, RegionPicker

#: Where ``epg_filter_state`` keeps which regions are collapsed: {code: bool}, and whether
#: the side list is.
_COLLAPSED = "on_now_group_collapsed"
_LIST_COLLAPSED = "on_now_regions_collapsed"
#: Where it keeps that the regions are listed A to Z instead of most watched first.
_REGIONS_AZ = "on_now_regions_az"
#: Under this width the side list collapses to its strip by itself.
NARROW_PX = 1000


class _EpgRegionsMixin(_EpgHiddenMixin):
    """See the module docstring."""

    def _make_region_picker(self) -> RegionPicker:
        picker = self.region_picker = RegionPicker(bool(self.config.epg_filter_state.get(_LIST_COLLAPSED, False)))
        picker.nameClicked.connect(self._on_region_clicked)
        picker.ticked.connect(lambda key, on: self._tick_region(key[1], on))
        picker.allClicked.connect(lambda: self._set_hidden_regions(set()))
        picker.noneClicked.connect(lambda: self._set_hidden_regions(set(self._region_counts())))
        picker.searchChanged.connect(self._draw_regions)
        picker.editingChanged.connect(self._draw_regions)
        picker.collapsedChanged.connect(self._remember_region_list)
        return picker

    # ── their order ────────────────────────────────────────────────────────

    @property
    def _regions_by_plays(self) -> bool:
        return not self.config.epg_filter_state.get(_REGIONS_AZ, False)

    def _make_region_rank_button(self) -> QPushButton:
        """The Sports view's "Most watched | A–Z", for the regions."""
        self.region_rank_btn = RegionPicker._link("", "")
        _icon_utils.set_button_icon(self.region_rank_btn, "sort")
        self.region_rank_btn.clicked.connect(self._toggle_region_rank)
        self._say_region_rank()
        return self.region_rank_btn

    def _say_region_rank(self) -> None:
        by_plays = self._regions_by_plays
        self.region_rank_btn.setText("Regions: most watched" if by_plays else "Regions: A–Z")
        self.region_rank_btn.setToolTip(
            "The regions whose channels you play most come first, then the rest A–Z.\nClick to list them all A–Z"
            if by_plays else "Click to put the regions whose channels you play most first")

    def _toggle_region_rank(self) -> None:
        self.config.epg_filter_state[_REGIONS_AZ] = self._regions_by_plays
        _cfgsave.save_soon(self)
        self._say_region_rank()
        self._apply_on_now_filters()
        self.on_now_list.scrollToTop()

    def _make_expand_buttons(self) -> tuple[QPushButton, QPushButton]:
        self.expand_all_btn = RegionPicker._link("Expand all", "Expand every region")
        self.expand_all_btn.clicked.connect(lambda: self._collapse_regions(False))
        self.collapse_all_btn = RegionPicker._link("Collapse all", "Collapse every region")
        self.collapse_all_btn.clicked.connect(lambda: self._collapse_regions(True))
        return self.expand_all_btn, self.collapse_all_btn

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self.region_picker.set_narrow(self.width() < NARROW_PX)

    def _remember_region_list(self, collapsed: bool) -> None:
        self.config.epg_filter_state[_LIST_COLLAPSED] = collapsed
        _cfgsave.save_soon(self)

    # ── names ──────────────────────────────────────────────────────────────

    def _country_name(self, code: str) -> str:
        return "Other" if code == OTHER else resolve_category_name(code, self.config) or code

    # ── the side list ──────────────────────────────────────────────────────

    def _region_counts(self) -> dict[str, int]:
        """Every region with something on now, hidden ones too, and how many shows each has."""
        shows: dict[str, set] = defaultdict(set)
        rules = GuideHidden.of(self.config)
        for p in self._on_now_programs:
            if rules.placeholder(p.title):
                continue
            shows[self._country_code(p.channel_db_id, rules)].add(show_key(p.title))
        return {code: len(found) for code, found in shows.items()}

    def _hidden_region_codes(self) -> set[str]:
        return {one_code_per_place(c) for c in self.config.epg_hidden_prefixes or []}

    def _draw_regions(self, *_args) -> None:
        """What On Now lists, in its order; every region there is while editing."""
        if self.region_picker.editing:
            hidden, counts = self._hidden_region_codes(), self._region_counts()
            regions = [Region(code, self._country_name(code), counts.get(code, 0), code not in hidden)
                       for code in counts.keys() | hidden]
            regions.sort(key=lambda r: (r.code == OTHER, r.name.casefold()))
        else:
            regions = [Region(c.code, self._country_name(c.code), c.count) for c in self._on_now_groups]
        if typed := self.region_picker.search.current_filter().strip().casefold():
            regions = [r for r in regions if typed in r.name.casefold() or r.code.casefold().startswith(typed)]
        self.region_picker.show_regions(regions)

    def _mark_region(self, code: str) -> None:
        self.region_picker.set_current(("region", code) if code else None)

    def _on_region_clicked(self, key: tuple) -> None:
        """Editing: tick or untick it. Otherwise go to it, opening it if it is collapsed."""
        code = key[1]
        if self.region_picker.editing:
            self._tick_region(code, code in self._hidden_region_codes())
            return
        if self.config.epg_filter_state.get(_COLLAPSED, {}).get(code):
            self._remember_collapsed({code: False})
            self._draw_on_now()
        self.on_now_list.go_to(code)
        self._mark_region(code)

    # ── which are listed ───────────────────────────────────────────────────

    def _tick_region(self, code: str, on: bool) -> None:
        hidden = self._hidden_region_codes()
        self._set_hidden_regions(hidden - {code} if on else hidden | {code})

    def _set_hidden_regions(self, codes: set[str]) -> None:
        kept = [c for c in self.config.epg_hidden_prefixes or [] if one_code_per_place(c) in codes]
        self.config.epg_hidden_prefixes = kept + sorted(codes - {one_code_per_place(c) for c in kept})
        # After the click is over: this redraws the row that was clicked.
        QTimer.singleShot(0, self._hidden_changed)

    # ── open and collapsed ─────────────────────────────────────────────────

    def _remember_collapsed(self, changes: dict[str, bool]) -> None:
        self.config.epg_filter_state[_COLLAPSED] = {**self.config.epg_filter_state.get(_COLLAPSED, {}), **changes}
        _cfgsave.save_soon(self)

    def _collapse_regions(self, collapse: bool) -> None:
        self._remember_collapsed({c.code: collapse for c in self._on_now_groups})
        self._draw_on_now()
        self.on_now_list.scrollToTop()

    def _region_heading_menu(self, row, global_pos) -> None:
        menu = QMenu(self)
        menu.addAction(f"{'Expand' if row.shut else 'Collapse'} {row.label}", lambda: self._on_now_toggled(row))
        menu.addSeparator()
        menu.addAction("Expand all", lambda: self._collapse_regions(False))
        menu.addAction("Collapse all", lambda: self._collapse_regions(True))
        menu.exec(global_pos)
