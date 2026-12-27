"""The Guide's Watchlist tab: what you watch for, as cards.

``_EpgWatchlistMixin`` is mixed into ``EpgView``; everything it calls on ``self`` that is
not here lives there. The cards (:mod:`streamselect.gui.watch_card`) come from the watch
rules. Your channels are their own tab (``epg_channels_mixin``).
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
from loguru import logger

from streamselect.core import app_tuning, watchlist
from streamselect.core.epg_utils import now_utc as _now_utc
from streamselect.core.guide_shows import WatchedShow, watched_shows
from streamselect.core.watchlist_matching import WatchRule
from streamselect.gui import cursor_affordance
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.detail_chips import make_chip
from streamselect.gui.epg_channel_maps import _EpgChannelMaps
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.tool_view import clear_layout
from streamselect.gui.watch_card import CARD_SPACING, WatchCard


class _EpgWatchlistMixin(_EpgChannelMaps):
    """Watchlist-tab methods for EpgView."""

    # ── building ───────────────────────────────────────────────────────────

    def _build_watchlist_tab(self) -> None:
        #: pattern -> (matched, suppressed, capped, description_gain) from the
        #: last background read; empty until the first payload lands ("counting…").
        self._rule_counts: dict[str, tuple[int, int, bool, int]] = {}
        self._watch_found: dict[str, list] | None = None     # term -> programmes; None = not read yet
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
        column.addStretch(1)
        self.watchlist_scroll.setWidget(body)
        layout.addWidget(self.watchlist_scroll, 1)
        self.stack.addWidget(page)
        self._show_note(self._shows_layout, "Loading your shows…")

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
        self._executor.submit(self._fetch_watchlist, rules, self._filtered_provider_ids())

    def _fetch_watchlist(self, rules: list[WatchRule], provider_ids: list[str]) -> None:
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.watchlist_page(rules, provider_ids)
            self._data_loaded.emit({"tab": "watchlist", **page})
        except Exception as e:
            logger.error(f"EpgView watchlist fetch error: {e}")
            self._data_loaded.emit({"tab": "watchlist", "error": True})

    def _take_watchlist(self, payload: dict) -> None:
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
        """Once a minute: move the bars along, and re-sort the cards when a show has
        started or ended since they were drawn."""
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
