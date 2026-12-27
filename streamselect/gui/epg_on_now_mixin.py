"""What's On's list, and what it shows on now: every show once, under its region.

``_EpgOnNowMixin`` is mixed into ``EpgView`` under ``_EpgWhatsOnMixin``, which has the
tab's controls, Later, search and the guide. The regions and their side list are
``epg_regions_mixin``, the filters ``epg_filters_mixin``. The list itself is :mod:`streamselect.gui.guide_show_list`; which shows there are, and on which
channel, is :mod:`streamselect.core.guide_shows`.

It also holds :meth:`_EpgOnNowMixin.show_epg_channel_menu`, the one right-click menu every
Guide surface opens.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Iterable

from PyQt6.QtWidgets import QDialog
from loguru import logger

from streamselect.core import feature_gates as _gates
from streamselect.core import watchlist
from streamselect.core.epg_utils import now_utc, when_text
from streamselect.core.filter_utils import global_exclusion_set
from streamselect.core.guide_hidden import CHANNEL, SHOW, GuideHidden
from streamselect.core.guide_shows import ON_NOW, OTHER, by_country, show_key
from streamselect.core.region_codes import REGION_FULL_NAMES, one_code_per_place
from streamselect.core.watchlist_matching import matches_any
from streamselect.data.plain import PlainRow
from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
from streamselect.gui.epg_channel_handlers import guide_channel_handlers
from streamselect.gui.epg_filters_mixin import _EpgFiltersMixin
from streamselect.gui.epg_widgets import _AssignCategoryDialog
from streamselect.gui.guide_rows import END, GO_LATER, HEADER, NAMELESS, GuideRow, build_rows
from streamselect.gui.guide_show_list import GuideShowList


class _EpgOnNowMixin(_EpgFiltersMixin):
    """See the module docstring."""

    def _make_show_list(self) -> GuideShowList:
        #: What is on now after Global Exclusions, what you hid from the guide included.
        self._on_now_programs: list[PlainRow] = []
        self._on_now_groups: list = []
        self._on_now_plays: dict[str, int] = {}
        #: region code -> how many shows (on now) or channels are listed of it.
        self._listed_regions: dict[str, int] = {}
        self._shut_times: set[str] = set()
        #: (group, show) keys whose channels are open; (group,) for its nameless ones.
        self._on_now_opened: set[tuple] = set()
        rows = self.on_now_list = GuideShowList()
        rows.rows_delegate.can_record = _gates.offered("record")
        rows.set_density(self.config.channel_list_density)
        rows.picked.connect(lambda row: self._emit_channel_selected(row.channel_id))
        rows.played.connect(lambda row: self._play_channel(row.channel_id))
        rows.toggled.connect(self._on_now_toggled)
        rows.hideRequested.connect(self._on_now_hide)
        rows.recordRequested.connect(self._on_now_record)
        rows.menuRequested.connect(self._on_now_menu)
        rows.headingMenuRequested.connect(self._region_heading_menu)
        rows.topChanged.connect(self._mark_region)
        return rows

    # ── reading ────────────────────────────────────────────────────────────

    def _reload_on_now(self) -> None:
        self.on_now_stats.setText("Loading…")
        self._executor.submit(self._fetch_on_now, self._filtered_provider_ids())

    def _fetch_on_now(self, provider_ids: list[str]) -> None:
        if not provider_ids:
            logger.warning("EpgView what's on: no EPG provider IDs — is EPG loaded?")
            self._data_loaded.emit({"tab": "on_now", "programs": [], "channels": set()})
            return
        from streamselect.data.tag_exclusions import excluded_tag_content_types
        from streamselect.data.layer import Data
        try:
            read_at = now_utc()
            page = Data(self.db).guide.whats_on_page(
                provider_ids,
                # Content-provenance Global Exclusion (paused-aware): AI content
                # leaves the guide like the channel list; membership-checked in the render.
                excluded_content_types=excluded_tag_content_types(self.config),
                # Measured audio contradicting an excluded prefix outranks it
                # (ledger D69), the exemption the channel list honours.
                exclusion_set=global_exclusion_set(self.config))
            self._on_now_excluded_ct_ids = page["excluded_ct_ids"]
            self._on_now_exempt_ids = page["exempt_ids"]
            self._on_now_languages = page["languages"]
            logger.debug(f"EpgView what's on: {len(page['programs'])} programmes from providers {provider_ids}")
            # Name, quality, prefix, title, region and year maps from stored fields.
            self._absorb_channel_fields(page["channel_fields"])
            self._data_loaded.emit({"tab": "on_now", "programs": page["programs"], "plays": page["country_plays"],
                                    "channels": page["channels"], "read_at": read_at,
                                    "last_start": page["last_start"], "guide_end": page["guide_end"]})
        except Exception as e:
            logger.error(f"EpgView what's on fetch error: {e}")
            self._data_loaded.emit({"tab": "on_now", "error": True})

    # ── drawing ────────────────────────────────────────────────────────────

    def _render_on_now(self, programs: list[PlainRow], plays: dict | None = None,
                       channels: set[str] | None = None) -> None:
        """Take in what is on now, and *channels* with a guide at all, then draw the page."""
        self._take_channels({p.channel_db_id for p in programs} if channels is None else channels)
        self._on_now_programs = [p for p in programs if p.channel_db_id in self._on_now_channels]
        self._on_now_plays = Counter()
        for code, n in (plays or {}).items():
            self._on_now_plays[one_code_per_place(code)] += n
        self._draw_whats_on()

    def _on_now_failed(self) -> None:
        """The read failed: keep what is listed, and say so."""
        self.on_now_stats.setText("The guide could not be read. It is tried again within a minute.")

    def _wanted(self):
        """Whether you watch for a programme: the matcher the watchlist query uses, so green
        means what it finds."""
        rules = watchlist.rules(self.config)
        return lambda p: matches_any(p.title, rules, p.description, p.is_live)

    def _sift(self, programmes: Iterable[PlainRow], hiding: GuideHidden) -> tuple[list, set, list]:
        """*programmes* as ``(to list, ids of those you hid, titles of placeholders)``."""
        found, placeholders = [], []
        for p in programmes:
            if hiding.placeholder(p.title):
                placeholders.append(p.title)
            else:
                found.append(p)
        hid = {id(p) for p in found if self._why_hidden(p.title, p.channel_db_id, hiding)}
        return (found if self._showing_hidden else [p for p in found if id(p) not in hid]), hid, placeholders

    def _draw_on_now(self) -> None:
        """List what is on now on the channels the filters leave, without the placeholders,
        and without what you hid unless it is being shown."""
        passing, hiding = self._passing(), GuideHidden.of(self.config)

        def region(p: PlainRow) -> str:
            return self._country_code(p.channel_db_id, hiding)

        shown, hid, placeholders = self._sift(
            (p for p in self._on_now_programs if p.channel_db_id in passing), hiding)
        shows: dict[str, set] = defaultdict(set)
        for p in shown:
            shows[region(p)].add(show_key(p.title))
        self._listed_regions = {code: len(found) for code, found in shows.items()}
        if not self._regions_grouped and self._only_region:
            shown = [p for p in shown if region(p) == self._only_region]
        self._on_now_groups = by_country(
            shown, region if self._regions_grouped else lambda p: ON_NOW, self._guide_channel,
            self.config.guide_channel_prefs, self._wanted(), self._region_plays, self._country_name,
            lambda p: id(p) in hid, self._show_order)
        self._end_rows = [GuideRow(END, GO_LATER, "That's everything on now. See what's on later")] if shown else []
        self._draw_rows()
        self.on_now_hidden_check.setText(f"Show what I hid ({len(hid):,})" if hid else "Show what I hid")
        self._show_placeholders(placeholders)
        count = sum(c.count for c in self._on_now_groups)
        channels = len({p.channel_db_id for p in shown})
        self.on_now_stats.setText(f"{count:,} show{'' if count == 1 else 's'} on {channels:,} channel"
                                  f"{'' if channels == 1 else 's'} now{self._of_all(hiding)}" if shown else self._nothing_on_now(bool(hid)))
        self.status_message.emit(f"EPG: {count:,} on now")

    def _of_all(self, hiding: GuideHidden) -> str:
        """", of 1,036": how many shows there are without the filters; "" when none is on."""
        if not any(self._ticked().values()):
            return ""
        everything, _hid, _placeholders = self._sift(self._on_now_programs, hiding)
        return f", of {len({(self._country_code(p.channel_db_id, hiding), show_key(p.title)) for p in everything}):,}"

    def _show_placeholders(self, titles: list[str]) -> None:
        """"12 placeholders like Off Air left out", which opens the words in Settings."""
        self.placeholders_btn.setVisible(bool(titles))
        if titles:
            usual = Counter(titles).most_common(1)[0][0]
            self.placeholders_btn.setText(
                f"{len(titles):,} placeholder{'' if len(titles) == 1 else 's'} like “{usual}” left out")

    def _nothing_on_now(self, some_hidden: bool) -> str:
        if any(self._ticked().values()):
            return "Nothing on now matches"
        if some_hidden:
            return "Everything on now is hidden. Tick Show what I hid, under Filters, to see it"
        return "The guide lists nothing on now"

    def _group_name(self, code: str) -> str:
        if code == ON_NOW:
            return "On now"
        return self._country_name(code) if self._by_region else when_text(datetime.fromisoformat(code))

    def _draw_rows(self) -> None:
        """The list from the groups it holds."""
        hiding = GuideHidden.of(self.config)
        self.on_now_list.set_recordings(self._recording_progress_rows())
        self.on_now_list.set_rows(build_rows(
            self._on_now_groups, {c.code: self._group_name(c.code) for c in self._on_now_groups},
            shut=self._collapsed(), opened=self._on_now_opened, preferred=self.config.guide_channel_prefs, words=self._words,
            region_of=lambda cid: self._country_name(self._country_code(cid, hiding)),
            why=lambda title, cid: self._why_hidden(title, cid, hiding)) + self._end_rows)
        self.column_heads.place()
        self._draw_regions()
        self._mark_region(self.on_now_list.top_region)

    # ── what a row does ────────────────────────────────────────────────────

    def _on_now_toggled(self, row: GuideRow) -> None:
        """Collapse or expand a group, a show's channels, or the channels whose guide says
        nothing; or go on to what is on later."""
        if row.key == GO_LATER:
            self._show_later(True)
            return
        if row.kind == HEADER:
            self._set_collapsed({row.key[1]: not row.shut})
        else:
            self._on_now_opened ^= {row.key[1:] if row.kind != NAMELESS else (row.key[1],)}
        self._draw_rows()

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
        if self._on_now_channels:
            self._draw_whats_on()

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

