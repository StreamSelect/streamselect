"""What's On's filters: which channels its list and its guide take programmes from.

``_EpgFiltersMixin`` is mixed into ``EpgView``. Every filter is about the channel (its
kind, picture, languages, region, and the Global Exclusions), so they are settled once,
as a set of channels, and On now, Later, search and the guide all read from that set.
"""

from __future__ import annotations

from collections import Counter

from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from streamselect.core.epg_channel_classify import classify_channel_content_type
from streamselect.core.filter_utils import global_exclusion_set, is_channel_excluded
from streamselect.core.guide_hidden import GuideHidden
from streamselect.core.quality_vocab import quality_display
from streamselect.core.region_codes import language_family
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.detail_chips import make_chip
from streamselect.gui.epg_regions_mixin import _EpgRegionsMixin
from streamselect.gui.guide_filter_panel import GuideFilterPanel, in_families
from streamselect.gui.region_picker import RegionPicker
from streamselect.gui.tool_view import clear_layout

#: kind -> (its heading, where ``epg_filter_state`` keeps what is ticked; empty = everything).
FILTERS = {"type": ("Type", "on_now_type_filter"), "quality": ("Quality", "on_now_quality_filter"),
           "language": ("Language", "on_now_language_filter"),
           "listings": ("Listings", "on_now_listings_filter")}
#: The kind of channel nothing places, and the picture or language nothing states.
_OTHER_CONTENT_TYPE = "Other"
_NOT_STATED = "Not stated"
#: A channel whose listings may be another station's (core/guide_copies).
_LESS_SURE = "Less sure"


class _EpgFiltersMixin(_EpgRegionsMixin):
    """See the module docstring."""

    def _init_filters(self) -> None:
        #: Every channel with a guide from now on that no Global Exclusion leaves out.
        self._on_now_channels: set[str] = set()
        self._on_now_languages: dict[str, set[str]] = {}
        self._channel_facts: dict[str, dict[str, set[str]]] = {}
        #: The one region a list by time is narrowed to; "" is all of them.
        self._only_region = ""

    # ── building ───────────────────────────────────────────────────────────

    def _make_filters_button(self) -> QPushButton:
        self.filters_btn = QPushButton("Filters")
        _theme.style(self.filters_btn, "FILTER_CONTROL_BTN")
        _icon_utils.set_button_icon(self.filters_btn, "dropdown_caret", trailing=True)
        self.filters_btn.setToolTip("Choose the types, qualities and languages to show")
        self.filters_btn.clicked.connect(self._open_filters)
        self.on_now_hidden_check = self._make_show_hidden_check()
        self.filter_panel = GuideFilterPanel({k: title for k, (title, _key) in FILTERS.items()},
                                             self.on_now_hidden_check, self)
        self.filter_panel.ticked.connect(self._on_filter_ticked)
        self.filter_panel.clearClicked.connect(self._clear_filters)
        return self.filters_btn

    def _make_filter_chips(self) -> QWidget:
        """The line that is there only while something is filtered: what, each with a ×."""
        self.filter_chips = QWidget()
        self._chips_row = QHBoxLayout(self.filter_chips)
        self._chips_row.setContentsMargins(0, 0, 0, 0)
        self._chips_row.setSpacing(6)
        self.filter_chips.hide()
        return self.filter_chips

    # ── what is ticked ─────────────────────────────────────────────────────

    def _ticked(self) -> dict[str, set[str]]:
        return {kind: set(self.config.epg_filter_state.get(key) or ()) for kind, (_title, key) in FILTERS.items()}

    def _tick(self, kind: str, values: set[str]) -> None:
        self.config.epg_filter_state[FILTERS[kind][1]] = sorted(values)
        _cfgsave.save_soon(self)

    def _on_filter_ticked(self, kind: str, value: str, on: bool) -> None:
        chosen = self._ticked()[kind]
        if kind == "language" and on:             # it takes its regional kinds along
            chosen = {v for v in chosen if language_family(v) != value}
        self._tick(kind, chosen | {value} if on else chosen - {value})
        self._filters_changed()

    def _clear_filters(self) -> None:
        for kind in FILTERS:
            self._tick(kind, set())
        self._only_region = ""
        self._filters_changed()

    def _clear_filter(self, kind: str) -> None:
        self._tick(kind, set())
        self._filters_changed()

    def _clear_only_region(self) -> None:
        self._only_region = ""
        self._filters_changed()

    def _filters_changed(self) -> None:
        self.filter_panel.show_ticked(self._ticked())
        self._draw_whats_on()
        self.on_now_list.scrollToTop()

    def _open_filters(self) -> None:
        hiding = GuideHidden.of(self.config)
        listed = [cid for cid in self._on_now_channels if self._showing_hidden or not self._why_hidden("", cid, hiding)]
        ticked = self._ticked()
        counts = {kind: Counter(v for cid in listed for v in self._facts(cid)[kind]) for kind in FILTERS}
        choices = {}
        for kind, found in counts.items():
            for value in ticked[kind]:            # ticked, and no channel has it now: still there to untick
                found[value] += 0
            for value in list(found):
                found[language_family(value) if kind == "language" else value] += 0
            choices[kind] = in_families(found, language_family if kind == "language" else str)
        self.filter_panel.open_under(self.filters_btn, choices, ticked)

    def _show_filters(self) -> None:
        """The button's count and the chips."""
        ticked = {kind: values for kind, values in self._ticked().items() if values}
        self.filters_btn.setText(f"Filters  {len(ticked)}" if ticked else "Filters")
        clear_layout(self._chips_row)
        narrowed = bool(self._only_region) and not self._regions_grouped
        for kind, values in ticked.items():
            self._add_chip(", ".join(sorted(values)), lambda _c=False, k=kind: self._clear_filter(k))
        if narrowed:
            self._add_chip(self._country_name(self._only_region), lambda _c=False: self._clear_only_region())
        if ticked:
            clear = RegionPicker._link("Clear all", "Show everything again")
            clear.clicked.connect(self._clear_filters)
            self._chips_row.addWidget(clear)
        self._chips_row.addStretch(1)
        self.filter_chips.setVisible(bool(ticked) or narrowed)

    def _add_chip(self, words: str, clear) -> None:
        chip = make_chip(f"{words}  ×", selected=True)
        chip.setToolTip(f"Stop showing only {words}")
        chip.clicked.connect(clear)
        self._chips_row.addWidget(chip)

    # ── which channels that leaves ─────────────────────────────────────────

    def _take_channels(self, channels: set[str]) -> None:
        """Hold *channels* without what a Global Exclusion leaves out: the shared predicate
        the channel list uses (prefix wins, region is the no-prefix fallback; P1-6). What
        you hid from the guide alone stays, to be listed when you ask for it."""
        excluded = global_exclusion_set(self.config)

        def kept(cid: str) -> bool:
            if not cid or cid in self._on_now_excluded_ct_ids:
                return False
            category = self.config.epg_category_overrides.get(cid) or self._channel_prefix_map.get(cid, "")
            return cid in self._on_now_exempt_ids or not is_channel_excluded(
                category, self._channel_region_map.get(cid, ""), excluded)
        self._on_now_channels = set(filter(kept, channels))
        self._channel_facts = {}

    def _facts(self, channel_id: str) -> dict[str, set[str]]:
        """What the filters ask of a channel: ``{kind: its values}``."""
        facts = self._channel_facts.get(channel_id)
        if facts is None:
            spoken = self._on_now_languages.get(channel_id) or {_NOT_STATED}
            facts = self._channel_facts[channel_id] = {
                "type": {classify_channel_content_type(
                    self._channel_name_map.get(channel_id, ""),
                    self._channel_prefix_map.get(channel_id, "")) or _OTHER_CONTENT_TYPE},
                # The picture its row shows: measured, else what its name claims.
                "quality": {quality_display(self._guide_channel(channel_id).quality) or _NOT_STATED},
                "listings": {_LESS_SURE} if self._guide_channel(channel_id).listed_as else set(),
                "language": spoken | {language_family(name) for name in spoken},
            }
        return facts

    def _passing(self) -> set[str]:
        """The channels the ticks leave, what you hid included."""
        ticked = [(kind, values) for kind, values in self._ticked().items() if values]
        return {cid for cid in self._on_now_channels
                if all(values & self._facts(cid)[kind] for kind, values in ticked)}

    def _listed_channels(self) -> set[str]:
        """The channels to read programmes of: :meth:`_passing`, without the channels and
        regions you hid unless they are being shown."""
        passing = self._passing()
        if self._showing_hidden:
            return passing
        hiding = GuideHidden.of(self.config)
        return {cid for cid in passing if not self._why_hidden("", cid, hiding)}
