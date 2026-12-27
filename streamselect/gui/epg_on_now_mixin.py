"""The Guide's On Now tab: every show on now, once, under its region.

``_EpgOnNowMixin`` is mixed into ``EpgView``; everything it calls on ``self`` that is not
here lives there. The regions and their side list are ``epg_regions_mixin``. The list
itself is :mod:`streamselect.gui.guide_show_list`; which shows there are, and on which
channel, is :mod:`streamselect.core.guide_shows`.

It also holds :meth:`_EpgOnNowMixin.show_epg_channel_menu`, the one right-click menu every
Guide surface opens.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from PyQt6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from loguru import logger

from streamselect.core import feature_gates as _gates
from streamselect.core import watchlist
from streamselect.core.epg_channel_classify import classify_channel_content_type
from streamselect.core.filter_utils import global_exclusion_set, is_channel_excluded
from streamselect.core.guide_hidden import CHANNEL, SHOW, GuideHidden
from streamselect.core.guide_shows import OTHER, by_country, says_live
from streamselect.core.quality_vocab import quality_display
from streamselect.core.region_codes import REGION_FULL_NAMES, one_code_per_place
from streamselect.core.watchlist_matching import matches_any
from streamselect.data.plain import PlainRow
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import theme as _theme
from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
from streamselect.gui.epg_channel_handlers import guide_channel_handlers
from streamselect.gui.epg_regions_mixin import _COLLAPSED, _EpgRegionsMixin
from streamselect.gui.epg_widgets import _AssignCategoryDialog
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.guide_rows import HEADER, NAMELESS, GuideRow, build_rows
from streamselect.gui.guide_show_list import GuideShowList
from streamselect.gui.scoped_filter_box import ScopedFilterBox

# Category value used for rows that classify_channel_content_type() couldn't place —
# the catch-all bucket surfaced in the "All Types ▼" dropdown.
_OTHER_CONTENT_TYPE = "Other"
#: The dropdowns' group for a channel nothing says the picture, or the language, of.
_NO_QUALITY = _NO_LANGUAGE = "Not stated"
#: Where ``epg_filter_state`` keeps whether only live shows are listed.
_LIVE_ONLY = "on_now_live_only"

#: Where ``epg_filter_state`` keeps the order of a region's shows, and the orders there are.
_SORT = "on_now_sort"
_SORT_LABELS = (("name", "A to Z"), ("ending", "Ending soonest"), ("started", "Just started"),
                ("watched", "Channels you watch most"))


class _EpgOnNowMixin(_EpgRegionsMixin):
    """On-Now-tab methods for EpgView."""

    # ── building ───────────────────────────────────────────────────────────

    def _build_on_now_tab(self) -> None:
        from streamselect.gui.chips import FilterDropdown, ToggleChip

        page = QWidget()
        across = QHBoxLayout(page)
        across.setContentsMargins(12, 12, 12, 12)
        across.setSpacing(6)
        across.addWidget(self._make_region_picker())
        layout = QVBoxLayout()
        layout.setSpacing(6)
        across.addLayout(layout, 1)

        top = QHBoxLayout()
        top.setSpacing(6)
        filters = QWidget()                 # wraps, so the page can still get narrow
        filter_row = FlowLayout(filters, spacing=6)
        top.addWidget(filters, 1)
        self.on_now_search = ScopedFilterBox("Search On Now…", debounce_ms=0)
        self.on_now_search.setMinimumWidth(120)
        self.on_now_search.setMaximumWidth(220)
        self.on_now_search.filterChanged.connect(self._on_now_searched)
        filter_row.addWidget(self.on_now_search)

        # What kind of channel (Sports/News/Kids/Movies/Music/Other), with the search.
        self.on_now_type_dropdown = FilterDropdown("All Types", {}, all_selected=True)
        self.on_now_type_dropdown.filter_changed.connect(
            lambda: self._on_now_narrowed(self.on_now_type_dropdown, "on_now_type_filter"))
        filter_row.addWidget(self.on_now_type_dropdown)
        self.on_now_quality_dropdown = FilterDropdown("All Qualities", {}, all_selected=True)
        self.on_now_quality_dropdown.filter_changed.connect(
            lambda: self._on_now_narrowed(self.on_now_quality_dropdown, "on_now_quality_filter"))
        filter_row.addWidget(self.on_now_quality_dropdown)
        self.on_now_language_dropdown = FilterDropdown("All Languages", {}, all_selected=True)
        self.on_now_language_dropdown.setToolTip("Taken from the channel's name, or guessed from its region")
        self.on_now_language_dropdown.filter_changed.connect(
            lambda: self._on_now_narrowed(self.on_now_language_dropdown, "on_now_language_filter"))
        filter_row.addWidget(self.on_now_language_dropdown)
        self.on_now_live_chip = ToggleChip("Live only", enabled=bool(self.config.epg_filter_state.get(_LIVE_ONLY)))
        self.on_now_live_chip.setToolTip("List only the shows the guide marks as live")
        self.on_now_live_chip.toggled_changed.connect(self._on_now_live_only)
        filter_row.addWidget(self.on_now_live_chip)
        self.on_now_sort_combo = QComboBox()
        self.on_now_sort_combo.setToolTip("The order of the shows in each region.\n"
                                          "The ones you watch for always come first.")
        self.on_now_sort_combo.setAccessibleName("Order of the shows in each region")
        for name, label in _SORT_LABELS:
            self.on_now_sort_combo.addItem(label, name)
        self.on_now_sort_combo.setCurrentIndex(max(0, self.on_now_sort_combo.findData(
            self.config.epg_filter_state.get(_SORT))))
        self.on_now_sort_combo.currentIndexChanged.connect(self._on_now_sorted)
        filter_row.addWidget(self.on_now_sort_combo)
        for button in (self._make_region_rank_button(), *self._make_expand_buttons()):
            top.addWidget(button)
        layout.addLayout(top)

        #: What is on now after Global Exclusions, what you hid from the guide included.
        self._on_now_programs: list[PlainRow] = []
        self._on_now_groups: list = []
        self._on_now_plays: dict[str, int] = {}
        self._on_now_languages: dict[str, set[str]] = {}
        #: (region, show) keys whose channels are open; (region,) for its nameless ones.
        self._on_now_opened: set[tuple] = set()
        self.on_now_list = GuideShowList()
        self.on_now_list.rows_delegate.can_record = _gates.offered("record")
        self.on_now_list.set_density(self.config.channel_list_density)
        self.on_now_list.picked.connect(lambda row: self._emit_channel_selected(row.channel_id))
        self.on_now_list.played.connect(lambda row: self._play_channel(row.channel_id))
        self.on_now_list.toggled.connect(self._on_now_toggled)
        self.on_now_list.hideRequested.connect(self._on_now_hide)
        self.on_now_list.recordRequested.connect(self._on_now_record)
        self.on_now_list.menuRequested.connect(self._on_now_menu)
        self.on_now_list.headingMenuRequested.connect(self._region_heading_menu)
        self.on_now_list.topChanged.connect(self._mark_region)
        layout.addWidget(self.on_now_list, 1)

        self.on_now_stats = QLabel("")
        _theme.style(self.on_now_stats, "LABEL_MUTED")
        foot = QHBoxLayout()
        foot.addWidget(self.on_now_stats)
        self.placeholders_btn = QPushButton("")
        self.placeholders_btn.setFlat(True)
        _theme.style(self.placeholders_btn, "LINK_BTN_SM")
        self.placeholders_btn.setToolTip("Titles that mean nothing is on.\nClick to choose the words that count, in Settings")
        self.placeholders_btn.clicked.connect(
            lambda: self._host().open_settings("Metadata", "Hide titles containing"))
        self.placeholders_btn.hide()
        foot.addWidget(self.placeholders_btn)
        foot.addStretch(1)
        # What is left out is all on this line; above, it would keep the page too wide
        # for the side list to collapse by itself.
        self.on_now_hidden_check = self._make_show_hidden_check()
        foot.addWidget(self.on_now_hidden_check)
        layout.addLayout(foot)
        self.stack.addWidget(page)

    # ── reading ────────────────────────────────────────────────────────────

    def _reload_on_now(self) -> None:
        self.on_now_stats.setText("Loading…")
        self._executor.submit(self._fetch_on_now, self._filtered_provider_ids())

    def _fetch_on_now(self, provider_ids: list[str]) -> None:
        if not provider_ids:
            logger.warning("EpgView on-now: no EPG provider IDs — is EPG loaded?")
            self._data_loaded.emit({"tab": "on_now", "programs": []})
            return
        from streamselect.data.tag_exclusions import excluded_tag_content_types
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.on_now_page(
                provider_ids,
                # Content-provenance Global Exclusion (paused-aware): AI content
                # leaves On Now like the channel list; membership-checked in the render.
                excluded_content_types=excluded_tag_content_types(self.config),
                # Measured audio contradicting an excluded prefix outranks it
                # (ledger D69), the exemption the channel list honours.
                exclusion_set=global_exclusion_set(self.config))
            self._on_now_excluded_ct_ids = page["excluded_ct_ids"]
            self._on_now_exempt_ids = page["exempt_ids"]
            self._on_now_languages = page["languages"]
            programs = page["programs"]
            logger.debug(f"EpgView on-now: {len(programs)} programmes from providers {provider_ids}")
            # Name, quality, prefix, title, region and year maps from stored fields.
            self._absorb_channel_fields(page["channel_fields"])
            self._data_loaded.emit({"tab": "on_now", "programs": programs,
                                    "plays": page["country_plays"]})
        except Exception as e:
            logger.error(f"EpgView on-now fetch error: {e}")
            self._data_loaded.emit({"tab": "on_now", "error": True})

    def _shown_on_now(self, programs: list[PlainRow]) -> list[PlainRow]:
        """*programs* without what a Global Exclusion leaves out: the shared predicate the
        channel list uses (prefix wins, region is the no-prefix fallback; P1-6). What you
        hid from the guide alone stays, to be listed when you ask for it."""
        excluded = global_exclusion_set(self.config)
        out = []
        for prog in programs:
            cid = prog.channel_db_id
            if not cid or cid in self._on_now_excluded_ct_ids:
                continue
            category = self.config.epg_category_overrides.get(cid) or self._channel_prefix_map.get(cid, "")
            if cid not in self._on_now_exempt_ids and is_channel_excluded(
                    category, self._channel_region_map.get(cid, ""), excluded):
                continue
            out.append(prog)
        return out

    # ── drawing ────────────────────────────────────────────────────────────

    def _render_on_now(self, programs: list[PlainRow], plays: dict | None = None) -> None:
        """Take in what is on now, refill the dropdowns, then draw the rows."""
        self._on_now_programs = self._shown_on_now(programs)
        self._on_now_plays = Counter()
        for code, n in (plays or {}).items():
            self._on_now_plays[one_code_per_place(code)] += n
        self._on_now_types = {
            p.channel_db_id: classify_channel_content_type(
                self._channel_name_map.get(p.channel_db_id, ""),
                self._channel_prefix_map.get(p.channel_db_id, "")) or _OTHER_CONTENT_TYPE
            for p in self._on_now_programs}
        self._refill(self.on_now_type_dropdown, dict(Counter(
            self._on_now_types[p.channel_db_id] for p in self._on_now_programs)),
            self.config.epg_filter_state.get("on_now_type_filter", []))
        self._refill(self.on_now_quality_dropdown, dict(Counter(
            self._on_now_quality(p.channel_db_id) for p in self._on_now_programs)),
            self.config.epg_filter_state.get("on_now_quality_filter", []))
        self._refill(self.on_now_language_dropdown, dict(Counter(
            language for p in self._on_now_programs for language in self._on_now_speaks(p.channel_db_id))),
            self.config.epg_filter_state.get("on_now_language_filter", []))
        self._apply_on_now_filters()

    def _on_now_failed(self) -> None:
        """The read failed: keep what is listed, and say so."""
        self.on_now_stats.setText("The guide could not be read. It is tried again within a minute.")

    def _on_now_searched(self, *_args) -> None:
        self._apply_on_now_filters()
        self.on_now_list.scrollToTop()

    def _on_now_sorted(self, *_args) -> None:
        self.config.epg_filter_state[_SORT] = self.on_now_sort_combo.currentData()
        _cfgsave.save_soon(self)
        self._apply_on_now_filters()
        self.on_now_list.scrollToTop()

    def _on_now_live_only(self, on: bool) -> None:
        self.config.epg_filter_state[_LIVE_ONLY] = bool(on)
        _cfgsave.save_soon(self)
        self._on_now_searched()

    def _on_now_speaks(self, channel_id: str) -> set[str]:
        """The languages a channel's tags give it."""
        return self._on_now_languages.get(channel_id) or {_NO_LANGUAGE}

    def _on_now_quality(self, channel_id: str) -> str:
        """The picture a channel's row shows: measured, else what its name claims."""
        return quality_display(self._guide_channel(channel_id).quality) or _NO_QUALITY

    def _apply_on_now_filters(self, *_args) -> None:
        """Draw the rows the search text and the dropdowns leave, without the placeholders,
        and without what you hid unless "Show hidden" is ticked."""
        q = self.on_now_search.text().strip().casefold()
        types, qualities = _narrowed(self.on_now_type_dropdown), _narrowed(self.on_now_quality_dropdown)
        languages, live_only = _narrowed(self.on_now_language_dropdown), self.on_now_live_chip.is_enabled()
        self._on_now_rules = hiding = GuideHidden.of(self.config)

        def region(p: PlainRow) -> str:
            return self._country_code(p.channel_db_id, hiding)

        def wanted(p: PlainRow) -> bool:
            cid = p.channel_db_id
            if types is not None and self._on_now_types[cid] not in types:
                return False
            if qualities is not None and self._on_now_quality(cid) not in qualities:
                return False
            if languages is not None and not languages & self._on_now_speaks(cid):
                return False
            if live_only and not (p.is_live or says_live(p.title)):
                return False
            return not q or any(q in text.casefold() for text in (
                p.title or "", self._channel_title_map.get(cid, ""), self._country_name(region(p))))

        found, placeholders = [], []
        for p in filter(wanted, self._on_now_programs):
            (placeholders if hiding.placeholder(p.title) else found).append(p)
        hid = {id(p) for p in found if self._why_hidden(p.title, p.channel_db_id, hiding)}
        shown = found if self._showing_hidden else [p for p in found if id(p) not in hid]
        rules = watchlist.rules(self.config)
        self._on_now_groups = by_country(
            shown, region, self._guide_channel, self.config.guide_channel_prefs,
            # Same matcher the watchlist query uses, so green means what it finds.
            lambda p: matches_any(p.title, rules, p.description, p.is_live),
            self._on_now_plays if self._regions_by_plays else {}, self._country_name, lambda p: id(p) in hid,
            self.on_now_sort_combo.currentData())
        self._draw_on_now()
        self.on_now_hidden_check.setText(f"Show hidden ({len(hid):,})" if hid else "Show hidden")
        self._show_placeholders([p.title for p in placeholders])
        shows = sum(c.count for c in self._on_now_groups)
        channels = len({p.channel_db_id for p in shown})
        self.on_now_stats.setText(f"{shows:,} show{'' if shows == 1 else 's'} on {channels:,} channel"
                                  f"{'' if channels == 1 else 's'} now" if shown else self._nothing_on_now(q, bool(hid)))
        self.status_message.emit(f"EPG: {shows:,} on now")

    def _show_placeholders(self, titles: list[str]) -> None:
        """"12 placeholders like Off Air left out", which opens the words in Settings."""
        self.placeholders_btn.setVisible(bool(titles))
        if titles:
            usual = Counter(titles).most_common(1)[0][0]
            self.placeholders_btn.setText(
                f"{len(titles):,} placeholder{'' if len(titles) == 1 else 's'} like “{usual}” left out")

    def _nothing_on_now(self, searching: str, some_hidden: bool) -> str:
        if searching or self.on_now_live_chip.is_enabled() or any(
                _narrowed(d) is not None for d in (self.on_now_type_dropdown, self.on_now_quality_dropdown,
                                                   self.on_now_language_dropdown)):
            return "Nothing on now matches"
        if some_hidden:
            return "Everything on now is hidden. Tick Show hidden to see it"
        return "The guide lists nothing on now"

    def _draw_on_now(self) -> None:
        searching = bool(self.on_now_search.text().strip())      # a match shows even in a collapsed region
        collapsed = self.config.epg_filter_state.get(_COLLAPSED, {})
        self.on_now_list.set_recordings(self._recording_progress_rows())
        self.on_now_list.set_rows(build_rows(
            self._on_now_groups, {c.code: self._country_name(c.code) for c in self._on_now_groups},
            shut={code for code, is_shut in collapsed.items() if is_shut}, opened=self._on_now_opened,
            preferred=self.config.guide_channel_prefs, everything_open=searching,
            why=lambda title, cid: self._why_hidden(title, cid, self._on_now_rules)))
        for button in (self.expand_all_btn, self.collapse_all_btn):
            button.setEnabled(bool(self._on_now_groups) and not searching)
        self._draw_regions()
        self._mark_region(self.on_now_list.top_region)

    @staticmethod
    def _refill(dropdown, counts: dict[str, int], saved: Iterable[str] = ()) -> None:
        """Give *dropdown* the groups on now, keeping what was chosen in it. Everything
        chosen stays everything, a group that just appeared included; the first time,
        *saved* is chosen (empty = everything)."""
        chosen = set(saved) if not dropdown.groups else (_narrowed(dropdown) or set())
        dropdown.selected_groups = (chosen & set(counts)) or set(counts)
        dropdown.update_groups(counts)

    def _on_now_narrowed(self, dropdown, kept_as: str) -> None:
        """Remember what is chosen in *dropdown*, then re-apply filters."""
        selected = dropdown.get_selected()
        # Empty-list sentinel = "all selected" (the established FilterDropdown
        # convention) so a future group absent from a stale save still defaults to visible.
        to_store = [] if (not selected or set(selected) == set(dropdown.groups)) else selected
        self.config.epg_filter_state[kept_as] = to_store
        _cfgsave.save_soon(self)
        self._apply_on_now_filters()

    # ── what a row does ────────────────────────────────────────────────────

    def _on_now_toggled(self, row: GuideRow) -> None:
        """Collapse or expand a region (remembered), a show's channels, or the channels
        whose guide says nothing."""
        if row.kind == HEADER:
            self._remember_collapsed({row.key[1]: not row.shut})
        else:
            self._on_now_opened ^= {row.key[1:] if row.kind != NAMELESS else (row.key[1],)}
        self._draw_on_now()

    def _on_now_hide(self, row: GuideRow) -> None:
        if row.hidden:
            self._unhide([(row.title, row.channel_id)])
            return
        self._show_hide_dialog(row.title, row.channel_id, row.channel.title,
                               self._country_code(row.channel_id))

    def _on_now_record(self, row: GuideRow) -> None:
        self._host().schedule_recording_from_programme(row.channel_id, row.start, row.stop, row.title)

    def _on_now_menu(self, rows: list[GuideRow], global_pos) -> None:
        self.show_epg_channel_menu([r.channel_id for r in rows], "epg_on_now", global_pos, items=rows)

    def _on_preference_changed(self) -> None:
        super()._on_preference_changed()
        if self._on_now_programs:
            self._apply_on_now_filters()

    def show_epg_channel_menu(self, channel_ids: list, surface: str, global_pos,
                              *, items: list | None = None) -> None:
        """Build and exec the channel menu for any EPG surface.

        The single seam every EPG surface asks for a channel menu, rather than
        one menu per surface. Everything derivable from a channel id is built
        here; what is about the SHOW (track it, hide it, record it, always watch
        it on this channel) is offered only when the caller says which one.

        Args:
            channel_ids: Selected channel ids (may contain falsy entries, which
                are filtered for context but kept for the menu's own bookkeeping).
            surface: The ``SURFACE_LAYOUTS`` key for this surface.
            global_pos: Where to pop the menu up, in global coordinates.
            items: The programmes behind the selection, one per channel id, each with
                ``channel_id``, ``title``, ``start`` and ``stop``.
        """
        from streamselect.data.layer import Data

        valid_ch_ids = [cid for cid in channel_ids if cid]
        if not channel_ids:
            return
        is_single = len(channel_ids) == 1

        # ── Build context ────────────────────────────────────────────────────
        ctx_kwargs: dict = {
            "channel_ids": valid_ch_ids or list(channel_ids),
            "surface": surface,
        }

        if is_single and valid_ch_ids:
            cid = valid_ch_ids[0]
            basics = Data(self.db).channels.menu_basics(cid)
            if basics:
                ctx_kwargs.update(basics, channel_found=True,
                                  epg_link_blocked=cid in (self.config.epg_link_blocklist or []))
            else:
                ctx_kwargs["channel_found"] = False
        else:
            ctx_kwargs["channel_found"] = True

        # REC-3: the row's own programme window, so "Record this programme"
        # schedules THIS airing rather than re-querying "what's on now".
        if is_single and items:
            ctx_kwargs.update(
                programme_start=items[0].start, programme_end=items[0].stop,
                programme_title=items[0].title,
                is_preferred=bool(valid_ch_ids)
                and self._preferred_channel(items[0].title) == valid_ch_ids[0],
            )

        ctx = ChannelMenuContext(**ctx_kwargs)

        # ── Build handlers ───────────────────────────────────────────────────
        host = self._host()
        handlers: dict = {}

        # Core single-select handlers (only offered for single selection)
        if is_single and valid_ch_ids:
            cid = valid_ch_ids[0]
            handlers.update(guide_channel_handlers(self, host, ctx, cid))

        # EPG-extra handlers
        watched = [cid for cid in valid_ch_ids if cid in self.config.epg_watchlist_channels]
        unwatched = [cid for cid in valid_ch_ids if cid not in self.config.epg_watchlist_channels]
        valid_ids_snap = valid_ch_ids[:]

        if unwatched:
            _unwatched_snap = unwatched[:]
            handlers["epg_watch"] = lambda ids=_unwatched_snap: [
                self._watch_channel(c) for c in ids
            ]

        if watched:
            _watched_snap = watched[:]
            handlers["epg_unwatch"] = lambda ids=_watched_snap: [
                self._unwatch_channel(c) for c in ids
            ]

        # Hidden already: bring it back. Else (or while any of them is not) hide it.
        shown_as = [(getattr(i, "title", ""), getattr(i, "channel_id", "")) for i in items or ()]
        why = [set(self._why_hidden(title, cid)) for title, cid in shown_as]
        if any(why):
            handlers["epg_unhide"] = lambda p=shown_as: self._unhide(p)
        if not why or not all(CHANNEL in w for w in why):
            handlers["epg_hide_channel"] = lambda ids=valid_ids_snap: self._hide_channels(ids)

        has_override = any(
            cid in self.config.epg_category_overrides for cid in valid_ch_ids
        )
        if has_override:
            handlers["epg_remove_override"] = lambda ids=valid_ids_snap: (
                self._remove_category_overrides(ids)
            )

        if surface == "guide_channels":
            handlers["guide_remove"] = lambda ids=valid_ids_snap: self._remove_your_channels(ids)

        if items:
            titles = list(dict.fromkeys(i.title for i in items if i.title))
            if titles:
                handlers["epg_track_show"] = lambda t=titles: self._track_shows(t)
                if not all(SHOW in w for w in why):
                    handlers["epg_hide_show"] = lambda t=titles: self._hide_titles(t)
            if is_single and titles and valid_ch_ids:
                handlers["guide_prefer"] = lambda t=titles[0], c=valid_ch_ids[0], on=ctx.is_preferred: (
                    self._set_preferred_channel(t, "" if on else c))
            handlers["epg_assign_category"] = lambda ids=valid_ids_snap: self._bulk_assign_category(ids)

        menu = build_channel_menu(ctx, handlers, parent=self)
        menu.exec(global_pos)

    def _bulk_assign_category(self, ch_ids: list[str]) -> None:
        dlg = _AssignCategoryDialog(self._known_categories(), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        code = dlg.category_code()
        if not code:
            return
        overrides = dict(self.config.epg_category_overrides)
        overrides.update(dict.fromkeys(ch_ids, code))
        self.config.epg_category_overrides = overrides
        self._hidden_changed()

    def _remove_category_overrides(self, ch_ids: list[str]) -> None:
        overrides = dict(self.config.epg_category_overrides)
        for cid in ch_ids:
            overrides.pop(cid, None)
        self.config.epg_category_overrides = overrides
        self._hidden_changed()

    def _known_categories(self) -> list[str]:
        existing = set(self.config.epg_category_overrides.values())
        visible = {self._country_code(p.channel_db_id) for p in self._on_now_programs} - {OTHER}
        return sorted(existing | visible | set(REGION_FULL_NAMES.keys()))

    def _track_shows(self, titles: list[str]) -> None:
        self._prompt_track(titles[0] if len(titles) == 1 else "")


def _narrowed(dropdown) -> set | None:
    """The groups chosen in *dropdown*, or None when that is all of them."""
    chosen = set(dropdown.get_selected())
    return None if not chosen or chosen == set(dropdown.groups) else chosen
