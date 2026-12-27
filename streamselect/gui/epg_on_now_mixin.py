"""The Guide's On Now tab: every show on now, once, under its country.

``_EpgOnNowMixin`` is mixed into ``EpgView``; everything it calls on ``self`` that is not
here lives there. The list itself is :mod:`streamselect.gui.guide_show_list`; which shows
there are, and on which channel, is :mod:`streamselect.core.guide_shows`.

It also holds :meth:`_EpgOnNowMixin.show_epg_channel_menu`, the one right-click menu every
Guide surface opens.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from loguru import logger

from streamselect.core import feature_gates as _gates
from streamselect.core import watchlist
from streamselect.core.epg_channel_classify import classify_channel_content_type
from streamselect.core.filter_utils import global_exclusion_set, is_channel_excluded
from streamselect.core.guide_shows import by_country
from streamselect.core.region_codes import REGION_FULL_NAMES, normalize_region_code
from streamselect.core.watchlist_matching import matches_any
from streamselect.data.plain import PlainRow
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import theme as _theme
from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
from streamselect.gui.details_versions import resolve_category_name
from streamselect.gui.epg_channel_handlers import guide_channel_handlers
from streamselect.gui.epg_channel_maps import _EpgChannelMaps
from streamselect.gui.epg_widgets import _AssignCategoryDialog
from streamselect.gui.guide_rows import HEADER, NAMELESS, GuideRow, build_rows
from streamselect.gui.guide_show_list import GuideShowList
from streamselect.gui.scoped_filter_box import ScopedFilterBox

# Category value used for rows that classify_channel_content_type() couldn't place —
# the catch-all bucket surfaced in the "All Types ▼" dropdown.
_OTHER_CONTENT_TYPE = "Other"
#: Where ``epg_filter_state`` keeps which countries are collapsed: {code: bool}.
_COLLAPSED = "on_now_group_collapsed"


class _EpgOnNowMixin(_EpgChannelMaps):
    """On-Now-tab methods for EpgView."""

    # ── building ───────────────────────────────────────────────────────────

    def _build_on_now_tab(self) -> None:
        from streamselect.gui.chips import FilterDropdown

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.on_now_search = ScopedFilterBox("Search On Now…", debounce_ms=0)
        self.on_now_search.setFixedWidth(220)
        self.on_now_search.filterChanged.connect(self._on_now_searched)
        filter_row.addWidget(self.on_now_search)

        self.on_now_prefix_dropdown = FilterDropdown("Country", {}, all_selected=True)
        self.on_now_prefix_dropdown.filter_changed.connect(self._apply_on_now_filters)
        filter_row.addWidget(self.on_now_prefix_dropdown)

        # What kind of channel (Sports/News/Kids/Movies/Music/Other), with the two above.
        self.on_now_type_dropdown = FilterDropdown("All Types", {}, all_selected=True)
        self.on_now_type_dropdown.filter_changed.connect(self._on_now_type_filter_changed)
        filter_row.addWidget(self.on_now_type_dropdown)
        filter_row.addStretch()

        self.filler_check_btn = QPushButton("Show All")
        self.filler_check_btn.setToolTip("Show the hidden channels and filler programmes too")
        self.filler_check_btn.setCheckable(True)
        self.filler_check_btn.setChecked(True)
        self.filler_check_btn.setFixedWidth(110)
        self.filler_check_btn.clicked.connect(self._on_filler_toggled)
        filter_row.addWidget(self.filler_check_btn)
        filter_row.addWidget(self._make_hidden_button())
        layout.addLayout(filter_row)

        self._on_now_programs: list[PlainRow] = []
        self._on_now_plays: dict[str, int] = {}
        #: (country, show) keys whose channels are open; (country,) for its nameless ones.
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
        layout.addWidget(self.on_now_list, 1)

        self.on_now_stats = QLabel("")
        _theme.style(self.on_now_stats, "LABEL_MUTED")
        layout.addWidget(self.on_now_stats)
        self.stack.addWidget(page)

    # ── reading ────────────────────────────────────────────────────────────

    def _reload_on_now(self) -> None:
        self.on_now_stats.setText("Loading…")
        self._executor.submit(self._fetch_on_now, self._filtered_provider_ids(),
                              self.filler_check_btn.isChecked())

    def _fetch_on_now(self, provider_ids: list[str], hide_filler: bool) -> None:
        if not provider_ids:
            logger.warning("EpgView on-now: no EPG provider IDs — is EPG loaded?")
            self._data_loaded.emit({"tab": "on_now", "programs": []})
            return
        from streamselect.data.tag_exclusions import excluded_tag_content_types
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.on_now_page(
                provider_ids, hide_filler=hide_filler,
                filler_patterns=self.config.epg_filler_patterns if hide_filler else [],
                dismissed=self._dismissed_ids(),
                hidden_titles=list(self.config.epg_hidden_titles or []),
                hidden_channel_ids=list(self.config.epg_hidden_channels or []),
                # Content-provenance Global Exclusion (paused-aware): AI content
                # leaves On Now like the channel list; membership-checked in the render.
                excluded_content_types=excluded_tag_content_types(self.config),
                # Measured audio contradicting an excluded prefix outranks it
                # (ledger D69), the exemption the channel list honours.
                exclusion_set=global_exclusion_set(self.config))
            self._on_now_excluded_ct_ids = page["excluded_ct_ids"]
            self._on_now_exempt_ids = page["exempt_ids"]
            programs = page["programs"]
            logger.debug(f"EpgView on-now: {len(programs)} programmes from providers {provider_ids}")
            # Name, quality, prefix, title, region and year maps from stored fields.
            self._absorb_channel_fields(page["channel_fields"])
            self._data_loaded.emit({"tab": "on_now", "programs": programs,
                                    "plays": page["country_plays"]})
        except Exception as e:
            logger.error(f"EpgView on-now fetch error: {e}")
            self._data_loaded.emit({"tab": "on_now", "error": True})

    @staticmethod
    def _on_now_hidden_prefixes(config) -> tuple[set[str], set[str]]:
        """The two On-Now exclusion layers, kept separate by matching semantics.

        Returns ``(epg_hidden, global_excluded)``:

        - **epg_hidden** — the EPG-specific ``epg_hidden_prefixes`` layer, a
          *prefix-only* membership set (never region), and NOT gated by
          ``global_filter_paused``.
        - **global_excluded** — the user's Global Exclusions, built by the
          canonical :func:`~streamselect.core.filter_utils.global_exclusion_set`
          (paused-aware, group→leaf-expanded). The render loop feeds this to
          :func:`~streamselect.core.filter_utils.is_channel_excluded` so the same
          "prefix wins, region is the no-prefix fallback" rule the channel list
          uses applies here too (P1-6) — hence the two sets cannot be merged
          into one prefix-membership set anymore.
        """
        epg_hidden = set(config.epg_hidden_prefixes or [])
        return epg_hidden, global_exclusion_set(config)

    def _country_code(self, channel_id: str) -> str:
        """The On Now section a channel belongs to: the category you gave it, else its
        country. "" when neither is known."""
        mine = self.config.epg_category_overrides.get(channel_id)
        return mine or normalize_region_code(self._channel_region_map.get(channel_id, "")
                                             or self._channel_prefix_map.get(channel_id, ""))

    def _country_name(self, code: str) -> str:
        return (resolve_category_name(code, self.config) or code) if code else "No country"

    def _shown_on_now(self, programs: list[PlainRow]) -> list[PlainRow]:
        """*programs* without what an exclusion or a hidden category leaves out."""
        # Two layers with different semantics (P1-6): the Guide's own hidden categories are
        # prefix-only; Global Exclusions use the shared predicate (prefix wins, region is
        # the no-prefix fallback), as the channel list does.
        epg_hidden, global_excluded = self._on_now_hidden_prefixes(self.config)
        out = []
        for prog in programs:
            cid = prog.channel_db_id
            if not cid or cid in self._on_now_excluded_ct_ids:
                continue
            category = self.config.epg_category_overrides.get(cid) or self._channel_prefix_map.get(cid, "")
            if category in epg_hidden or (epg_hidden and self._country_code(cid) in epg_hidden):
                continue
            if cid not in self._on_now_exempt_ids and is_channel_excluded(
                    category, self._channel_region_map.get(cid, ""), global_excluded):
                continue
            out.append(prog)
        return out

    # ── drawing ────────────────────────────────────────────────────────────

    def _render_on_now(self, programs: list[PlainRow], plays: dict | None = None) -> None:
        """Take in what is on now, refill the two dropdowns, then draw the rows."""
        self._on_now_programs = self._shown_on_now(programs)
        self._on_now_plays = Counter()
        for code, n in (plays or {}).items():
            self._on_now_plays[normalize_region_code(code)] += n
        self._on_now_types = {
            p.channel_db_id: classify_channel_content_type(
                self._channel_name_map.get(p.channel_db_id, ""),
                self._channel_prefix_map.get(p.channel_db_id, "")) or _OTHER_CONTENT_TYPE
            for p in self._on_now_programs}
        self._refill(self.on_now_prefix_dropdown, dict(Counter(
            self._country_name(self._country_code(p.channel_db_id)) for p in self._on_now_programs)))
        self._refill(self.on_now_type_dropdown, dict(Counter(
            self._on_now_types[p.channel_db_id] for p in self._on_now_programs)),
            self.config.epg_filter_state.get("on_now_type_filter", []))
        self._apply_on_now_filters()
        self._update_filler_btn_label()

    def _on_now_failed(self) -> None:
        """The read failed: keep what is listed, and say so."""
        self.on_now_stats.setText("The guide could not be read. It is tried again within a minute.")

    def _on_now_searched(self, *_args) -> None:
        self._apply_on_now_filters()
        self.on_now_list.scrollToTop()

    def _apply_on_now_filters(self, *_args) -> None:
        """Draw the rows the search text and the two dropdowns leave."""
        q = self.on_now_search.text().strip().casefold()
        countries = _narrowed(self.on_now_prefix_dropdown)
        types = _narrowed(self.on_now_type_dropdown)

        def wanted(p: PlainRow) -> bool:
            cid = p.channel_db_id
            country = self._country_name(self._country_code(cid))
            if (countries is not None and country not in countries) or (
                    types is not None and self._on_now_types[cid] not in types):
                return False
            return not q or any(q in text.casefold() for text in (
                p.title or "", self._channel_title_map.get(cid, ""), country))

        shown = [p for p in self._on_now_programs if wanted(p)]
        rules = watchlist.rules(self.config)
        groups = by_country(shown, lambda p: self._country_code(p.channel_db_id), self._guide_channel,
                            self.config.guide_channel_prefs,
                            # Same matcher the watchlist query uses, so green means what it finds.
                            lambda p: matches_any(p.title, rules, p.description, p.is_live),
                            self._on_now_plays, self._country_name)
        self._on_now_groups = groups
        self._draw_on_now(searching=bool(q))
        shows = sum(len(c.shows) for c in groups)
        channels = len({p.channel_db_id for p in shown})
        self.on_now_stats.setText(f"{shows:,} show{'' if shows == 1 else 's'} on {channels:,} channel"
                                  f"{'' if channels == 1 else 's'} now" if shown else self._nothing_on_now(q))
        self.status_message.emit(f"EPG: {shows:,} on now")

    def _nothing_on_now(self, searching: str) -> str:
        if searching or self._on_now_programs:
            return "Nothing on now matches"
        return "The guide lists nothing on now"

    def _draw_on_now(self, *, searching: bool = False) -> None:
        collapsed = self.config.epg_filter_state.get(_COLLAPSED, {})
        self.on_now_list.set_recordings(self._recording_progress_rows())
        self.on_now_list.set_rows(build_rows(
            self._on_now_groups, {c.code: self._country_name(c.code) for c in self._on_now_groups},
            shut={code for code, is_shut in collapsed.items() if is_shut}, opened=self._on_now_opened,
            preferred=self.config.guide_channel_prefs, everything_open=searching))

    @staticmethod
    def _refill(dropdown, counts: dict[str, int], saved: Iterable[str] = ()) -> None:
        """Give *dropdown* the groups on now, keeping what was chosen in it. Everything
        chosen stays everything, a group that just appeared included; the first time,
        *saved* is chosen (empty = everything)."""
        chosen = set(saved) if not dropdown.groups else (_narrowed(dropdown) or set())
        dropdown.selected_groups = (chosen & set(counts)) or set(counts)
        dropdown.update_groups(counts)

    def _on_now_type_filter_changed(self) -> None:
        """Persist the "All Types" selection to config, then re-apply filters."""
        selected = self.on_now_type_dropdown.get_selected()
        all_types = set(self.on_now_type_dropdown.groups.keys())
        # Empty-list sentinel = "all selected" (the established FilterDropdown
        # convention) so a future type absent from a stale save still defaults to visible.
        to_store = [] if (not selected or set(selected) == all_types) else selected
        self.config.epg_filter_state["on_now_type_filter"] = to_store
        _cfgsave.save_soon(self)
        self._apply_on_now_filters()

    # ── what a row does ────────────────────────────────────────────────────

    def _on_now_toggled(self, row: GuideRow) -> None:
        """Collapse or expand a country (remembered), a show's channels, or the channels
        whose guide says nothing."""
        if row.kind == HEADER:
            collapsed = dict(self.config.epg_filter_state.get(_COLLAPSED, {}))
            collapsed[row.key[1]] = not row.shut
            self.config.epg_filter_state[_COLLAPSED] = collapsed
            _cfgsave.save_soon(self)
        else:
            self._on_now_opened ^= {row.key[1:] if row.kind != NAMELESS else (row.key[1],)}
        self._draw_on_now(searching=bool(self.on_now_search.text().strip()))

    def _on_now_hide(self, row: GuideRow) -> None:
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

        handlers["epg_hide_channel"] = lambda ids=valid_ids_snap: self._bulk_hide_channels(ids)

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
                handlers["epg_hide_show"] = lambda t=titles: self._bulk_hide_titles(t)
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
        self.config.save()
        self._reload_on_now()

    def _remove_category_overrides(self, ch_ids: list[str]) -> None:
        overrides = dict(self.config.epg_category_overrides)
        for cid in ch_ids:
            overrides.pop(cid, None)
        self.config.epg_category_overrides = overrides
        _cfgsave.save_soon(self)
        self._reload_on_now()
        self._render_hidden()

    def _bulk_hide_channels(self, ch_ids: list[str]) -> None:
        hidden = list(self.config.epg_hidden_channels or [])
        for cid in ch_ids:
            if cid and cid not in hidden:
                hidden.append(cid)
        self.config.epg_hidden_channels = hidden
        _cfgsave.save_soon(self)
        self._reload_on_now()

    def _bulk_hide_titles(self, titles: list[str]) -> None:
        hidden = list(self.config.epg_hidden_titles or [])
        hidden.extend(t for t in titles if t not in hidden)
        self.config.epg_hidden_titles = hidden
        _cfgsave.save_soon(self)
        self._reload_on_now()

    def _known_categories(self) -> list[str]:
        existing = set(self.config.epg_category_overrides.values())
        visible = {self._country_code(p.channel_db_id) for p in self._on_now_programs} - {""}
        return sorted(existing | visible | set(REGION_FULL_NAMES.keys()))

    def _track_shows(self, titles: list[str]) -> None:
        self._prompt_track(titles[0] if len(titles) == 1 else "")


def _narrowed(dropdown) -> set | None:
    """The groups chosen in *dropdown*, or None when that is all of them."""
    chosen = set(dropdown.get_selected())
    return None if not chosen or chosen == set(dropdown.groups) else chosen
