"""The Guide's Watchlist tab: your shows as cards, your channels on a timeline.

``_EpgWatchlistMixin`` is mixed into ``EpgView``; everything it calls on ``self`` that is
not here lives there. The two halves are read apart and drawn as each arrives: the cards
(:mod:`streamselect.gui.watch_card`) come from the watch rules, the timeline
(:mod:`streamselect.gui.guide_timeline`) from the channels you pinned, marked favourite and
play most, with suggestions last.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
from loguru import logger

from streamselect.core import app_tuning, watchlist
from streamselect.core.epg_utils import now_utc as _now_utc
from streamselect.core.guide_shows import WatchedShow, watched_shows
from streamselect.core.watchlist_matching import WatchRule, matches_any
from streamselect.gui import cursor_affordance
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.detail_chips import make_chip
from streamselect.gui.epg_channel_maps import _EpgChannelMaps
from streamselect.gui.epg_widgets import ProgrammeRef, _parse_iso
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.guide_timeline import GuideTimeline, TimelineGroup, TimelineRow, blocks_of
from streamselect.gui.sidebar.base import GroupHeading
from streamselect.gui.tool_view import clear_layout
from streamselect.gui.watch_card import CARD_SPACING, WatchCard

#: How long before now the timeline starts, so what is on now shows where it began.
TIMELINE_BACK = timedelta(minutes=30)
#: How long a suggestion you removed stays away.
DISMISSED_FOR = timedelta(days=7)
#: ``data/guide_pages.your_channels`` groups, as headed here.
GROUP_LABELS = {"pinned": "Pinned", "favourites": "Favorites", "often": "Watched most",
                "suggested": "Suggested channels"}
GROUP_TIPS = {"suggested": "These often show content you watch for"}


class _EpgWatchlistMixin(_EpgChannelMaps):
    """Watchlist-tab methods for EpgView."""

    # ── building ───────────────────────────────────────────────────────────

    def _build_watchlist_tab(self) -> None:
        #: pattern -> (matched, suppressed, capped, description_gain) from the
        #: last background read; empty until the first payload lands ("counting…").
        self._rule_counts: dict[str, tuple[int, int, bool, int]] = {}
        self._watch_found: dict[str, list] | None = None     # term -> programmes; None = not read yet
        self._yours: dict | None = None                      # the last your_channels answer
        self._watch_cards: list[WatchCard] = []
        #: term -> the shows on its card whose channels are open.
        self._watch_opened: dict[str, set[str]] = {}
        self._watch_editing: set[str] = set()
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        # The same editor that EDITS an entry composes one, behind a disclosure: the
        # form you fill in is the form you come back to.
        from streamselect.gui.watch_rule_editor import WatchRuleEditor

        self._new_item_btn = QPushButton("Track Something New")
        _icon_utils.set_button_icon(self._new_item_btn, "add")
        _theme.style(self._new_item_btn, "WATCHLIST_TRACK_CTA")
        cursor_affordance.set_clickable(self._new_item_btn)
        self._new_item_btn.setToolTip("Watch for a show or keyword across all of your sources")
        self._new_item_btn.clicked.connect(self._toggle_compose)
        new_row = QHBoxLayout()
        new_row.addWidget(self._new_item_btn)
        new_row.addStretch()
        layout.addLayout(new_row)

        self._compose_editor = WatchRuleEditor(compose=True)
        self._compose_editor.setVisible(False)
        self._compose_editor.rule_committed.connect(self._on_compose_committed)
        self._compose_editor.cancelled.connect(self._close_compose)
        layout.addWidget(self._compose_editor)

        self.watchlist_scroll = QScrollArea()
        self.watchlist_scroll.setWidgetResizable(True)
        self.watchlist_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.watchlist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 4, 0, 8)
        column.setSpacing(8)
        self._shows_host = QWidget()
        self._shows_layout = QVBoxLayout(self._shows_host)
        self._shows_layout.setContentsMargins(0, 0, 0, 0)
        self._shows_layout.setSpacing(6)
        column.addWidget(self._shows_host)
        column.addWidget(self._make_channels_band())
        self.channels_note = QLabel("")
        self.channels_note.setWordWrap(True)
        _theme.style(self.channels_note, "META_HINT")
        self.channels_note.hide()
        column.addWidget(self.channels_note)
        self.timeline = GuideTimeline(TIMELINE_BACK, app_tuning.span("guide_ahead"))
        self.timeline.picked.connect(self._emit_channel_selected)
        self.timeline.played.connect(self._play_channel)
        self.timeline.pinToggled.connect(
            lambda cid, on: self._watch_channel(cid) if on else self._unwatch_channel(cid))
        self.timeline.removeRequested.connect(lambda cid: self._remove_your_channels([cid]))
        self.timeline.menuRequested.connect(self._timeline_menu)
        column.addWidget(self.timeline)
        column.addStretch(1)
        self.watchlist_scroll.setWidget(body)
        layout.addWidget(self.watchlist_scroll, 1)
        layout.addWidget(self.timeline.bar)       # below the page, so it is always in reach
        self.stack.addWidget(page)
        self._show_note(self._shows_layout, "Loading your shows…")

    def _make_channels_band(self) -> QWidget:
        """The "Your channels" heading, with the way back for the ones you removed."""
        band = QWidget()
        band.setObjectName("sectionHeader")
        band.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        _theme.style(band, "SECTION_HEADER_TINT")
        row = QHBoxLayout(band)
        row.setContentsMargins(6, 3, 6, 3)
        row.addWidget(GroupHeading("Your channels"), 1)
        self.removed_btn = QPushButton("")
        self.removed_btn.setFlat(True)
        _theme.style(self.removed_btn, "LINK_BTN_SM")
        self.removed_btn.setToolTip("The channels you took off this list, to bring one back")
        self.removed_btn.clicked.connect(self._show_hidden_page)
        row.addWidget(self.removed_btn)
        return band

    @staticmethod
    def _show_note(layout, text: str) -> None:
        clear_layout(layout)
        note = QLabel(text)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _theme.style(note, "EMPTY_LABEL")
        layout.addWidget(note)

    # ── reading ────────────────────────────────────────────────────────────

    def _reload_watchlist(self) -> None:
        # WL-1: RULES, not bare pattern strings — as_rules() would otherwise
        # default every row to whole-word PHRASE and drop its excludes.
        rules = list(watchlist.rules(self.config))
        provider_ids = self._filtered_provider_ids()
        self._executor.submit(self._fetch_watchlist, rules, provider_ids)
        self._executor.submit(self._fetch_your_channels, [r.key for r in rules], provider_ids)

    def _fetch_watchlist(self, rules: list[WatchRule], provider_ids: list[str]) -> None:
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.watchlist_page(rules, provider_ids)
            self._data_loaded.emit({"tab": "watchlist", **page})
        except Exception as e:
            logger.error(f"EpgView watchlist fetch error: {e}")
            self._data_loaded.emit({"tab": "watchlist", "error": True})

    def _fetch_your_channels(self, terms: list[str], provider_ids: list[str]) -> None:
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.your_channels(
                provider_ids, pinned=list(self.config.epg_watchlist_channels),
                removed=list(self.config.guide_channels_removed), dismissed=self._dismissed_ids(),
                terms=terms, now=_now_utc(), back=TIMELINE_BACK, ahead=app_tuning.span("guide_ahead"),
                most_played=app_tuning.value("guide_most_played"),
                suggestions=app_tuning.value("guide_suggestions"), within=app_tuning.span("guide_repeat"))
            self._data_loaded.emit({"tab": "channels", **page})
        except Exception as e:
            logger.error(f"EpgView channels fetch error: {e}")
            self._data_loaded.emit({"tab": "channels", "error": True})

    # ------------------------------------------------------------------
    # Main-thread render slots
    # ------------------------------------------------------------------

    def _on_data_loaded(self, payload: dict) -> None:
        tab = payload["tab"]
        if tab == "watchlist":
            if payload.get("error"):
                self._show_note(self._shows_layout, "Your shows could not be read from the guide. "
                                "Open the guide again to retry.")
                return
            self._absorb_channel_fields(payload["channel_fields"])
            self._rule_counts = payload["rule_counts"]
            live, coming = payload["live_data"], payload["watchlist_data"]
            self._watch_found = {term: [*live.get(term, []), *coming.get(term, [])]
                                 for term in {*live, *coming}}
            self._render_watchlist()
        elif tab == "channels":
            self.channels_note.setVisible(bool(payload.get("error")))
            if payload.get("error"):
                self.channels_note.setText("Your channels could not be read. Open the guide again to retry.")
                return
            self._absorb_channel_fields(payload["channel_fields"])
            self._yours = payload
            self._render_your_channels()
        elif tab == "on_now":
            if payload.get("error"):
                self._on_now_failed()
            else:
                self._render_on_now(payload["programs"], payload.get("plays"))
        elif tab == "browse":
            self._take_browse_page(payload)

    # ── your shows ─────────────────────────────────────────────────────────

    def _shows_of(self, term: str, now: datetime) -> list[WatchedShow]:
        return watched_shows((self._watch_found or {}).get(term, []), now, app_tuning.span("guide_repeat"),
                             self._guide_channel, self.config.guide_channel_prefs)

    def _render_watchlist(self) -> None:
        """The cards, what is on now first, then one line for what isn't scheduled."""
        terms = watchlist.patterns(self.config)
        self._watch_cards = []
        if not terms:
            self._show_note(self._shows_layout, "You aren't watching for anything yet.\n"
                            "Add a show or keyword above to get started.")
            return
        clear_layout(self._shows_layout)
        now = self._watch_drawn_at = _now_utc()
        found = [(term, self._shows_of(term, now)) for term in terms]
        scheduled = [(t, s) for t, s in found if s]
        scheduled.sort(key=lambda ts: (ts[1][0].on_now is None, ts[1][0].first.start))
        quiet = [t for t, s in found if not s]
        cards = QWidget()
        flow = FlowLayout(cards, spacing=CARD_SPACING)
        for term, shows in scheduled + [(t, []) for t in quiet if t in self._watch_editing]:
            flow.addWidget(self._make_watch_card(term, shows, now))
        self._shows_layout.addWidget(cards)
        quiet = [t for t in quiet if t not in self._watch_editing]
        if quiet:
            self._shows_layout.addWidget(self._make_quiet_line(quiet))

    def _make_watch_card(self, term: str, shows: list[WatchedShow], now: datetime) -> WatchCard:
        card = WatchCard(term, shows, now, preferred=self.config.guide_channel_prefs,
                         opened=self._watch_opened.get(term, set()))
        card.playRequested.connect(self._play_channel)
        card.picked.connect(self._emit_channel_selected)
        card.preferRequested.connect(self._set_preferred_channel)
        card.searchRequested.connect(self.search_requested)
        card.removeRequested.connect(self._remove_pattern)
        card.openChanged.connect(lambda key, on, t=term: self._open_on_card(t, key, on))
        card.menuRequested.connect(lambda row, pos: self.show_epg_channel_menu(
            [row.channel_id], "epg_on_now", pos, items=[row]))
        self._attach_rule_editor(card.editor_slot, term, card.edit_btn)
        card.edit_btn.clicked.connect(lambda _=False, c=card: self._edit_toggled(c))
        self._watch_cards.append(card)
        if term in self._watch_editing:
            self._watch_editing.discard(term)
            card.edit_btn.click()
        return card

    def _edit_toggled(self, card: WatchCard) -> None:
        """The rule editor of *card* opened or closed; it stays so across a redraw."""
        self._watch_editing ^= {card.term}
        card.sync_width(editing=card.term in self._watch_editing)
        if card.term not in self._watch_editing and not card.shows:
            self._render_watchlist()              # it had a card only to be edited

    def _open_on_card(self, term: str, key: str, on: bool) -> None:
        opened = self._watch_opened.setdefault(term, set())
        opened.add(key) if on else opened.discard(key)
        self._render_watchlist()

    def _make_quiet_line(self, terms: list[str]) -> QWidget:
        """"Nothing scheduled:" and each such item, to edit or remove."""
        line = QWidget()
        flow = FlowLayout(line, spacing=6)
        label = QLabel("Nothing scheduled:")
        _theme.style(label, "META_HINT")
        flow.addWidget(label)
        for term in terms:
            chip = make_chip(term)
            chip.setToolTip(f'Nothing in the guide for "{term}" in the next two days. Click to edit or remove it')
            chip.clicked.connect(lambda _=False, t=term: self._edit_quiet(t))
            flow.addWidget(chip)
        return line

    def _edit_quiet(self, term: str) -> None:
        self._watch_editing.add(term)
        self._render_watchlist()

    def _watching_tick(self) -> None:
        """Once a minute: move the bars and the now line along, and re-sort the cards when
        a show has started or ended since they were drawn."""
        self.timeline.update()
        if not self._watch_found or not self._watch_cards:
            return
        now, drawn = _now_utc(), self._watch_drawn_at
        changed = any(drawn < t <= now for progs in self._watch_found.values() for p in progs
                      for t in (p.start_time, p.stop_time))
        if changed and not self._watch_editing:      # never under someone typing a rule
            self._render_watchlist()
        else:
            for card in self._watch_cards:
                card.tick(now)

    # ── your channels ──────────────────────────────────────────────────────

    def _render_your_channels(self) -> None:
        page = self._yours
        if page is None:
            return
        rules = watchlist.rules(self.config)
        pinned = set(self.config.epg_watchlist_channels)

        def row(cid: str) -> TimelineRow:
            n = page["matches"].get(cid, 0)
            return TimelineRow(
                self._guide_channel(cid),
                blocks_of(page["programmes"][cid], lambda p: matches_any(p.title, rules, p.description, p.is_live)),
                page["states"][cid], cid in pinned,
                f"{n} show{'' if n == 1 else 's'} you watch for in the next week" if n else "")

        self.timeline.set_groups([TimelineGroup(GROUP_LABELS[name], tuple(row(cid) for cid in ids),
                                               GROUP_TIPS.get(name, ""))
                                  for name, ids in page["groups"]])
        if not page["groups"]:
            self.channels_note.setText("Channels you pin, mark as favorites or play often are listed here.")
            self.channels_note.show()
        gone = len(self.config.guide_channels_removed) + len(self._dismissed_ids())
        self.removed_btn.setText(f"{gone} removed")
        self.removed_btn.setVisible(bool(gone))

    def _timeline_menu(self, row: TimelineRow, block, global_pos) -> None:
        items = [ProgrammeRef(row.channel.id, block.title, block.start, block.stop)] if block else None
        self.show_epg_channel_menu([row.channel.id], "guide_channels", global_pos, items=items)

    def _remove_your_channels(self, channel_ids: list[str]) -> None:
        """Take channels off the list. A suggestion only goes for a while, since what it
        shows changes; the others stay away until brought back."""
        suggested = {cid for name, ids in (self._yours or {}).get("groups", ()) if name == "suggested" for cid in ids}
        until = (datetime.now(timezone.utc) + DISMISSED_FOR).isoformat()
        removed = list(self.config.guide_channels_removed)
        for cid in channel_ids:
            if cid in suggested:
                self.config.epg_dismissed_channels[cid] = until
            elif cid not in removed:
                removed.append(cid)
        self.config.guide_channels_removed = removed
        self.config.epg_watchlist_channels = [c for c in self.config.epg_watchlist_channels if c not in channel_ids]
        _cfgsave.save_soon(self)
        self.watchlist_changed.emit()
        self._reload_watchlist()

    def _restore_your_channel(self, channel_id: str) -> None:
        self.config.guide_channels_removed = [c for c in self.config.guide_channels_removed if c != channel_id]
        self.config.epg_dismissed_channels.pop(channel_id, None)
        _cfgsave.save_soon(self)
        self._render_hidden()

    def _dismissed_ids(self) -> set[str]:
        """The suggestions you removed that are still away."""
        now = _now_utc()
        return {cid for cid, until in self.config.epg_dismissed_channels.items() if _parse_iso(until) > now}

    def _on_preference_changed(self) -> None:
        super()._on_preference_changed()
        if self._watch_found is not None:
            self._render_watchlist()

    # ── the rules ──────────────────────────────────────────────────────────

    def _attach_rule_editor(self, layout, pattern: str, toggle_btn) -> None:
        """Hang the collapsed rule row in a card."""
        from streamselect.gui.watch_rule_editor import attach_rule_editor

        attach_rule_editor(self, layout, pattern, toggle_btn)

    def _on_rule_changed(self, pattern: str, rule) -> None:
        """Persist an edited rule, then refresh everything that reads rules."""
        from streamselect.gui.watch_rule_editor import apply_rule_change

        if rule.term and rule.term.casefold() != pattern.casefold() and pattern in self._watch_editing:
            self._watch_editing = (self._watch_editing - {pattern}) | {rule.term}
        apply_rule_change(self, pattern, rule)

    def _toggle_compose(self) -> None:
        """Show or hide the new-entry form."""
        showing = not self._compose_editor.isVisible()
        self._compose_editor.setVisible(showing)
        _icon_utils.set_button_icon(self._new_item_btn, "collapse" if showing else "add")
        if showing:
            self._compose_editor.include_input.setFocus()

    def _close_compose(self) -> None:
        """Hide the form and reset it, so the next open starts clean."""
        self._compose_editor.set_rule(WatchRule(term=""))
        self._compose_editor.setVisible(False)
        _icon_utils.set_button_icon(self._new_item_btn, "add")

    def _on_compose_committed(self, rule) -> None:
        """Store a newly composed entry with every field it was given.

        Two writes rather than one: ``add`` creates the row (it is the only
        path that knows how to, and it de-duplicates), then ``update`` puts the
        match settings on it.
        """
        if not watchlist.add(self.config, rule.term):
            self._close_compose()
            return
        watchlist.update(
            self.config, rule.term,
            whole_word=rule.whole_word,
            exclude=rule.exclude,
            match_mode=rule.match_mode,
            search_description=rule.search_description,
        )
        self.watchlist_changed.emit()
        self._close_compose()
        self._reload_watchlist()

    def _add_pattern(self, pattern: str) -> None:
        if watchlist.add(self.config, pattern):
            self.watchlist_changed.emit()
            self._reload_watchlist()

    def _remove_pattern(self, pattern: str) -> None:
        if watchlist.remove(self.config, pattern):
            self._watch_editing.discard(pattern)
            self.watchlist_changed.emit()
            self._reload_watchlist()
