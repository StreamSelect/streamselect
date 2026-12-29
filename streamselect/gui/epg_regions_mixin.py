"""What's On by region: the side list, which regions are open, and which are listed.

``_EpgRegionsMixin`` is mixed into ``EpgView`` under ``_EpgOnNowMixin``, which draws the
shows. A region you untick here is hidden from the whole guide (``core/guide_hidden``).
"""

from __future__ import annotations

from collections import defaultdict

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMenu

from streamselect.core.guide_hidden import GuideHidden
from streamselect.core.guide_shows import OTHER, show_key
from streamselect.core.region_codes import one_code_per_place
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui.details_versions import resolve_category_name
from streamselect.gui.epg_hidden_mixin import _EpgHiddenMixin
from streamselect.gui.qt_text_utils import escape_mnemonic
from streamselect.gui.region_picker import Region, RegionPicker

#: Where ``epg_filter_state`` keeps which regions are collapsed: {code: bool}, and whether
#: the side list is.
_COLLAPSED = "on_now_group_collapsed"
_LIST_COLLAPSED = "on_now_regions_collapsed"
#: Where it keeps how the regions are listed: most watched first, A to Z, or not grouped.
_REGIONS = "whats_on_regions"
BY_PLAYS, BY_NAME, NOT_GROUPED = "watched", "name", "none"
#: Before there were three, this said A to Z (true) or most watched (false).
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
    def _region_order(self) -> str:
        state = self.config.epg_filter_state
        return state.get(_REGIONS) or (BY_NAME if state.get(_REGIONS_AZ) else BY_PLAYS)

    def _set_region_order(self, order: str) -> None:
        self.config.epg_filter_state[_REGIONS] = order
        _cfgsave.save_soon(self)
        self._draw_whats_on()
        self.on_now_list.scrollToTop()

    @property
    def _region_plays(self) -> dict[str, int]:
        """What the regions are ordered by, before their names."""
        return self._on_now_plays if self._region_order != BY_NAME else {}

    @property
    def _regions_grouped(self) -> bool:
        """Whether what is on screen is grouped by region, so that a region is a place to
        go to. When it is not, picking one narrows the list to it."""
        return self._region_order != NOT_GROUPED and (self._guide_shown or not self._by_time)

    def _in_region_order(self, codes) -> list[str]:
        plays = self._region_plays
        return sorted(codes, key=lambda c: (c == OTHER, -plays.get(c, 0), self._country_name(c).casefold()))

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
        """The regions of what is listed, in their order; every region there is while editing."""
        if self.region_picker.editing:
            hidden, counts = self._hidden_region_codes(), self._region_counts()
            regions = [Region(code, self._country_name(code), counts.get(code, 0), code not in hidden)
                       for code in counts.keys() | hidden]
            regions.sort(key=lambda r: (r.code == OTHER, r.name.casefold()))
        else:
            unit, tail = ("show", " on now") if self._on_now_only else ("channel", "")
            regions = [Region(code, self._country_name(code), self._listed_regions[code], unit=unit, tail=tail)
                       for code in self._in_region_order(self._listed_regions)]
        if typed := self.region_picker.search.current_filter().strip().casefold():
            regions = [r for r in regions if typed in r.name.casefold() or r.code.casefold().startswith(typed)]
        self.region_picker.show_regions(regions)

    def _mark_region(self, code: str) -> None:
        if not self._regions_grouped:
            code = self._only_region
        self.region_picker.set_current(("region", code) if code else None)

    def _on_region_clicked(self, key: tuple) -> None:
        """Editing: tick or untick it. Grouped by region: go to it, opening it if it is
        collapsed. Else show only it, or everything again."""
        code = key[1]
        if self.region_picker.editing:
            self._tick_region(code, code in self._hidden_region_codes())
            return
        if not self._regions_grouped:
            self._only_region = "" if code == self._only_region else code
            self._filters_changed()
            return
        if self.config.epg_filter_state.get(_COLLAPSED, {}).get(code):
            self._remember_collapsed({code: False})
            self._redraw_groups()
        self._go_to_region(code)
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

    def _collapse_groups(self, collapse: bool) -> None:
        """Every region, or every half hour of a list by time."""
        self._set_collapsed({c.code: collapse for c in self._on_now_groups})
        self._redraw_groups()
        self.on_now_list.scrollToTop()

    def _set_collapsed(self, changes: dict[str, bool]) -> None:
        if self._by_region:
            self._remember_collapsed(changes)
        else:                                      # a half hour is gone tomorrow: not remembered
            self._shut_times = {c for c in self._shut_times if changes.get(c, True)} | {c for c, on in changes.items() if on}

    def _collapsed(self) -> set[str]:
        """The groups of the list that are collapsed."""
        if not self._by_region:
            return self._shut_times
        return {code for code, shut in self.config.epg_filter_state.get(_COLLAPSED, {}).items() if shut}

    def _region_heading_menu(self, row, global_pos) -> None:
        menu = QMenu(self)
        menu.addAction(escape_mnemonic(f"{'Expand' if row.shut else 'Collapse'} {row.label}"), lambda: self._on_now_toggled(row))
        menu.addSeparator()
        menu.addAction("Expand all", lambda: self._collapse_groups(False))
        menu.addAction("Collapse all", lambda: self._collapse_groups(True))
        menu.exec(global_pos)
