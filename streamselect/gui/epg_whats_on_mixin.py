"""The Guide's What's On tab: every channel's programmes, as a list or as a guide.

``_EpgWhatsOnMixin`` is mixed into ``EpgView``. One line of controls decides what both
views show. The list has three forms: what is on now, by region (``epg_on_now_mixin``);
Later, by half hour from a time you pick; and what a search finds, on now and then later.
Later and search are read a few half hours at a time as you scroll. The guide is My
Channels' timeline with every channel on it, and reads the programmes of those in view.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from loguru import logger
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QActionGroup
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from streamselect.core import app_tuning
from streamselect.core.epg_utils import later_times, now_utc, when_text
from streamselect.core.guide_hidden import SHOW, GuideHidden
from streamselect.core.guide_shows import ON_NOW, WholeWords, by_start, says
from streamselect.core.quality_vocab import quality_tier_rank
from streamselect.core.search_history import GUIDE as _GUIDE_SEARCHES
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import search_history_list as _search_history
from streamselect.gui import theme as _theme
from streamselect.gui.channel_list_delegate import DENSITY_COMPACT
from streamselect.gui.channel_list_section_band import ALL, WORD
from streamselect.gui.chips import ToggleChip, chip_track
from streamselect.gui.epg_channels_mixin import TIMELINE_BACK
from streamselect.gui.epg_on_now_mixin import _EpgOnNowMixin
from streamselect.gui.epg_regions_mixin import _COLLAPSED, BY_NAME, BY_PLAYS, NOT_GROUPED
from streamselect.gui.epg_widgets import ProgrammeRef
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.guide_column_heads import GuideColumnHeads
from streamselect.gui.guide_rows import END, GO_LATER, GuideRow
from streamselect.gui.guide_timeline import CLOCK_H, GuideTimeline, TimelineGroup, TimelineRow, blocks_of
from streamselect.gui.scoped_filter_box import ScopedFilterBox

#: Where ``epg_filter_state`` keeps which view is shown, and each view's order.
_VIEW = "whats_on_view"
LIST, GUIDE = "list", "guide"
#: ... and whether a search is for whole words only.
_WHOLE_WORDS = "whats_on_whole_words"
_SORT = {LIST: "on_now_sort", GUIDE: "whats_on_guide_sort"}
_FIRST_SORT = {LIST: "name", GUIDE: "watched"}
_SORT_LABELS = (("name", "A to Z"), ("ending", "Ends soonest"), ("started", "Just started"),
                ("channel", "Channel"), ("quality", "Quality"), ("watched", "Channels you watch most"))
_REGION_LABELS = ((BY_PLAYS, "Most watched first"), (BY_NAME, "A to Z"), (NOT_GROUPED, "Not grouped"))
#: Programmes read at once for Later: a page is the half hours it takes to have this many.
_PAGE_SIZE = 300


#: ``_search_in``: only what is on now.
ON_NOW_ONLY = "now"


@dataclass(eq=False)
class _Reading:
    """What Later or a search has read so far."""

    start: datetime
    words: str
    asked: set                                    # every channel the filters left
    channels: set                                 # of those, the ones pages are read for
    next: datetime | None                         # where the next page starts; None = no more
    only_now: bool = False                        # a search of what is on now alone
    programs: list = field(default_factory=list)
    loading: bool = False
    failed: bool = False
    times: list | None = None                     # when the matches are; None = all of the guide counts
    jumped: bool = False                          # the guide was moved to its first match
    matching: set | None = None                   # the channels a search found something on


class _EpgWhatsOnMixin(_EpgOnNowMixin):
    """See the module docstring."""

    # ── building ───────────────────────────────────────────────────────────

    def _build_whats_on_tab(self) -> None:
        self._init_filters()
        self._reading: _Reading | None = None
        self._later_from: datetime | None = None  # None = on now
        #: What a search is narrowed to: "" (any time), ON_NOW_ONLY, or the time it starts from.
        self._search_in: str | datetime = ""
        self._read_at = now_utc()                 # when what is on now was read
        self._last_start: datetime | None = None
        self._guide_end: datetime | None = None
        self._guide_blocks: dict[str, tuple] = {}
        self._end_rows: list[GuideRow] = []

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 8)
        layout.setSpacing(8)
        layout.addLayout(self._make_controls())
        layout.addWidget(self._make_filter_chips())
        across = QHBoxLayout()
        across.setSpacing(6)
        across.addWidget(self._make_region_picker())
        across.addWidget(self._make_views(), 1)
        layout.addLayout(across, 1)

        foot = QHBoxLayout()
        self.on_now_stats = QLabel("")
        _theme.style(self.on_now_stats, "LABEL_MUTED")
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
        layout.addLayout(foot)
        self.stack.addWidget(page)
        self._say_controls()

    def _make_controls(self) -> QHBoxLayout:
        top = QHBoxLayout()
        top.setSpacing(6)
        wrapping = QWidget()                      # wraps, so the page can still get narrow
        row = FlowLayout(wrapping, spacing=8)
        row.setContentsMargins(0, 0, 0, 0)
        top.addWidget(wrapping, 1)
        self.on_now_search = ScopedFilterBox("Search shows, channels and regions…")
        self.on_now_search.setFixedWidth(270)
        self.on_now_search.setToolTip("Finds what is on now and everything after it, by title, description,\n"
                                      "channel or region")
        self.on_now_search.filterChanged.connect(self._on_now_searched)
        self.search_history = _search_history.attach(self.on_now_search, self, _GUIDE_SEARCHES)
        row.addWidget(self.on_now_search)

        self.list_chip = ToggleChip("List", segment="first")
        self.guide_chip = ToggleChip("Guide", segment="last")
        self.list_chip.setToolTip("Every show once, with the channels it is on")
        self.guide_chip.setToolTip("Every channel once, with its programmes along the hours")
        self.list_chip.clicked.connect(lambda: self._show_view(LIST))
        self.guide_chip.clicked.connect(lambda: self._show_view(GUIDE))
        row.addWidget(chip_track(self.list_chip, self.guide_chip))

        self.on_now_chip = ToggleChip("On now", segment="first")
        self.later_chip = ToggleChip("Later", segment="last")
        self.on_now_chip.clicked.connect(lambda: self._show_later(False))
        self.later_chip.clicked.connect(lambda: self._show_later(True))
        row.addWidget(chip_track(self.on_now_chip, self.later_chip))
        self.later_combo = QComboBox()
        self.later_combo.setToolTip("The time to start from")
        self.later_combo.setAccessibleName("The time to start from")
        self.later_combo.currentIndexChanged.connect(lambda _i: self._start_from(self.later_combo.currentData()))
        row.addWidget(self.later_combo)
        row.addWidget(self._make_filters_button())
        self.all_chip = ToggleChip(ALL, segment="first")
        self.word_chip = ToggleChip(WORD, segment="last")
        self.all_chip.setToolTip("Find the letters anywhere: “news” is in 10News too")
        self.word_chip.setToolTip("Find whole words only: “news” is in BBC News, not in 10News")
        self.all_chip.clicked.connect(lambda: self._find_whole_words(False))
        self.word_chip.clicked.connect(lambda: self._find_whole_words(True))
        self.how_found = chip_track(self.all_chip, self.word_chip)
        row.addWidget(self.how_found)                 # last, so nothing moves when a search shows it
        self.later_combo.setMinimumHeight(self.filters_btn.sizeHint().height())

        self.order_btn = QPushButton("")
        _theme.style(self.order_btn, "FILTER_CONTROL_BTN")
        _icon_utils.set_button_icon(self.order_btn, "dropdown_caret", trailing=True)
        self.order_btn.clicked.connect(
            lambda: self._order_menu().exec(self.order_btn.mapToGlobal(self.order_btn.rect().bottomLeft())))
        top.addWidget(self.order_btn)
        return top

    def _make_views(self) -> QStackedWidget:
        listed = QWidget()
        column = QVBoxLayout(listed)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        rows = self._make_show_list()
        rows.verticalScrollBar().valueChanged.connect(self._read_on)
        rows.picked.connect(self.search_history.used)
        rows.played.connect(self.search_history.used)
        self.column_heads = GuideColumnHeads(rows)
        self.column_heads.picked.connect(self._set_show_order)
        column.addWidget(self.column_heads)
        column.addWidget(rows, 1)

        guide = QWidget()
        column = QVBoxLayout(guide)
        column.setContentsMargins(0, 0, 0, 0)
        self.all_channels = GuideTimeline(TIMELINE_BACK, app_tuning.span("guide_ahead"),
                                          removable=False, name="Every channel")
        self.all_channels.picked.connect(self._emit_channel_selected)
        self.all_channels.played.connect(self._play_channel)
        self.all_channels.picked.connect(self.search_history.used)
        self.all_channels.played.connect(self.search_history.used)
        self.all_channels.pinToggled.connect(self._pin_from_guide)
        self.all_channels.groupToggled.connect(self._collapse_channels)
        self.all_channels.menuRequested.connect(self._guide_menu)
        self.all_channels.readWanted.connect(self._read_channels)
        self.guide_scroll = self.all_channels.scroller()
        self.guide_scroll.verticalScrollBar().valueChanged.connect(
            lambda _v: self._mark_region(self.all_channels.group_at_top()))
        self.guide_empty = QPushButton("")
        self.guide_empty.setFlat(True)
        _theme.style(self.guide_empty, "LINK_BTN_SM")
        self.guide_empty.clicked.connect(lambda: self._show_later(True))
        self.guide_empty.hide()
        column.addWidget(self.guide_empty, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(self.guide_scroll, 1)
        column.addWidget(self.all_channels.bar)   # below the page, so it is always in reach

        self.whats_on_views = QStackedWidget()
        self.whats_on_views.addWidget(listed)
        self.whats_on_views.addWidget(guide)
        return self.whats_on_views

    # ── what the controls say ──────────────────────────────────────────────

    @property
    def _words(self) -> str:
        words = self.on_now_search.current_filter()
        return WholeWords(words) if words and self.config.epg_filter_state.get(_WHOLE_WORDS) else words

    def _say_how_found(self) -> None:
        """All | Word is there while there is a search, with the half in use lit."""
        whole = bool(self.config.epg_filter_state.get(_WHOLE_WORDS))
        self.how_found.setVisible(bool(self._words))
        self.all_chip.set_enabled(not whole)
        self.word_chip.set_enabled(whole)

    def _find_whole_words(self, whole: bool) -> None:
        self.config.epg_filter_state[_WHOLE_WORDS] = whole
        _cfgsave.save_soon(self)
        self._draw_whats_on()

    @property
    def _start(self) -> datetime | None:
        """The time picked beside Later, while it is lit."""
        if self._words:
            return self._search_in if isinstance(self._search_in, datetime) else None
        return self._later_from

    @property
    def _guide_shown(self) -> bool:
        return self.config.epg_filter_state.get(_VIEW) == GUIDE

    @property
    def _by_time(self) -> bool:
        """Whether the list goes by half hour: Later does, and what a search finds."""
        return bool(self._words) or self._later_from is not None

    @property
    def _on_now_only(self) -> bool:
        return not (self._guide_shown or self._by_time)

    @property
    def _by_region(self) -> bool:
        """Whether the list's own groups are regions."""
        return self._region_order != NOT_GROUPED and not self._by_time

    @property
    def _show_order(self) -> str:
        view = GUIDE if self._guide_shown else LIST
        return self.config.epg_filter_state.get(_SORT[view]) or _FIRST_SORT[view]

    def _say_controls(self) -> None:
        """Bring every control in line with what is shown."""
        self._say_how_found()
        guide, searching = self._guide_shown, bool(self._words)
        now = self._search_in == ON_NOW_ONLY if searching else self._later_from is None
        later = self._start is not None if searching else not now
        for chip, on in ((self.list_chip, not guide), (self.guide_chip, guide),
                         (self.on_now_chip, now), (self.later_chip, later)):
            chip.setChecked(on)
        self.later_combo.setVisible(later)
        any_time = "Show matches at any time again"
        self.on_now_chip.setToolTip((any_time if now else "Only matches on now") if searching else
                                    "Go to the current time" if guide else "Only what is on now")
        self.later_chip.setToolTip((any_time if later else "Only matches that start later, from a time you pick")
                                   if searching else "What starts later, from a time you pick")
        self.whats_on_views.setCurrentIndex(int(guide))
        order = dict(_SORT_LABELS)[self._show_order]
        self.order_btn.setText("Order: Start time" if self._by_time and not guide else f"Order: {order}")
        self.order_btn.setToolTip(f"By half hour, and in each: {order}" if self._by_time and not guide else
                                  "The order of the regions, and of what is in each.\n"
                                  "What you watch for always comes first in the list.")
        self.column_heads.setVisible(not guide and self.config.channel_list_density == DENSITY_COMPACT)
        self.column_heads.show_order(self._show_order)
        self._show_filters()

    def _order_menu(self) -> QMenu:
        menu = QMenu(self)
        for heading, choices, now, pick in (
                ("Regions", _REGION_LABELS, self._region_order, self._set_region_order),
                ("Channels" if self._guide_shown else "Shows", _SORT_LABELS, self._show_order, self._set_show_order)):
            menu.addSection(heading)
            group = QActionGroup(menu)
            for name, label in choices:
                if name == "channel" and self._guide_shown:
                    continue                      # there, A to Z is by channel
                action = menu.addAction(label, lambda n=name, p=pick: p(n))
                action.setCheckable(True)
                action.setChecked(name == now)
                group.addAction(action)
        return menu

    # ── what the controls do ───────────────────────────────────────────────

    def _set_show_order(self, order: str) -> None:
        self.config.epg_filter_state[_SORT[GUIDE if self._guide_shown else LIST]] = order
        _cfgsave.save_soon(self)
        self._draw_whats_on()
        self.on_now_list.scrollToTop()

    def _show_view(self, view: str) -> None:
        self.config.epg_filter_state[_VIEW] = view
        _cfgsave.save_soon(self)
        self._draw_whats_on()
        self._to_chosen_time()

    def _show_later(self, later: bool) -> None:
        """On now, or later: from the time last picked while it is still to come. A search is
        narrowed to it, and to neither by a second click."""
        if self._words:
            lit = self._start is not None if later else self._search_in == ON_NOW_ONLY
            if later:
                self._fill_times()
            self._search_in = "" if lit else self.later_combo.currentData() if later else ON_NOW_ONLY
        elif later:
            self._fill_times()
            self._later_from = self.later_combo.currentData()
        else:
            self._later_from, self._only_region = None, ""
        self._draw_whats_on()
        self.on_now_list.scrollToTop()
        self._to_chosen_time()

    def _start_from(self, t: datetime) -> None:
        if self._words:
            self._search_in = t
        else:
            self._later_from = t
        self._draw_whats_on()
        self.on_now_list.scrollToTop()
        self._to_chosen_time()

    def _fill_times(self) -> None:
        """The times still to come, keeping the one picked."""
        picked, times = self.later_combo.currentData(), later_times(self._guide_end)
        self.later_combo.blockSignals(True)
        self.later_combo.clear()
        for t in times:
            self.later_combo.addItem(f"From {when_text(t)}", t)
        self.later_combo.setCurrentIndex(times.index(picked) if picked in times else 0)
        self.later_combo.blockSignals(False)

    def _to_chosen_time(self) -> None:
        if self._guide_shown:
            self.all_channels.show_from(self._start or now_utc() - TIMELINE_BACK)
            self._to_first_match()

    def _to_first_match(self) -> None:
        """Bring what a search found into view: now, when some of it is on, else the first
        of it among the channels read."""
        reading = self._reading
        if not self._words or reading is None or not self._guide_shown:
            return
        if self.all_channels.cuts:                # it starts at the first match
            self.all_channels.bar.setValue(0)
            return
        if self._start is None and self._found_on_now(reading.channels, reading.words):
            self.all_channels.show_from(now_utc() - TIMELINE_BACK)
            return
        since = self._start or self._read_at
        starts = [b.start for _top, row in self.all_channels.placed for b in row.blocks
                  if b.start >= since and b.says(reading.words)]
        if starts:
            self.all_channels.show_from(min(starts))

    def _on_now_searched(self, *_args) -> None:
        if not self._words:
            self._search_in = ""                  # the next one starts at any time
        self._draw_whats_on()
        self.on_now_list.scrollToTop()

    # ── drawing ────────────────────────────────────────────────────────────

    def _take_whats_on(self, payload: dict) -> None:
        """Main-thread slot for ``_fetch_on_now``."""
        self._read_at = payload.get("read_at") or now_utc()
        self._last_start, self._guide_end = payload.get("last_start"), payload.get("guide_end")
        self._guide_blocks, self._reading = {}, None
        ahead = (self._guide_end or self._read_at) - self._read_at
        self.all_channels.set_ahead(max(ahead, app_tuning.span("guide_ahead")))
        if self._start is not None:
            self._fill_times()                    # the one picked may have passed
            if self._words:
                self._search_in = self.later_combo.currentData()
            else:
                self._later_from = self.later_combo.currentData()
        self._render_on_now(payload["programs"], payload.get("plays"), payload["channels"])

    def _draw_whats_on(self) -> None:
        """Draw what the controls ask for: from what is held, reading only what is not."""
        self._say_controls()
        if not self._on_now_only:
            self._show_placeholders([])
        if self._on_now_only:
            self._draw_on_now()
            return
        channels = self._listed_channels()
        if self._guide_shown:
            self._draw_guide(channels, self._want(channels) if self._words else None)
        else:
            self._draw_by_time(channels, self._want(channels))
            self._read_on()

    def _redraw_groups(self) -> None:
        """A group was collapsed or expanded."""
        self._draw_whats_on() if self._guide_shown else self._draw_rows()

    def _go_to_region(self, code: str) -> None:
        if not self._guide_shown:
            self.on_now_list.go_to(code)
            return
        for top, group in self.all_channels.headings:
            if group.name == code:
                self.guide_scroll.verticalScrollBar().setValue(top - CLOCK_H)

    # ── by time: Later, and a search ───────────────────────────────────────

    def _named(self, channels: set[str], words: str) -> frozenset[str]:
        """The channels a search finds by their own name or their region's."""
        hiding = GuideHidden.of(self.config)
        return frozenset(cid for cid in channels if says(self._channel_title_map.get(cid, ""), words)
                         or says(self._country_name(self._country_code(cid, hiding)), words))

    def _want(self, channels: set[str]) -> _Reading:
        """The reading for these *channels*: the one there is when it covers them, so a
        filter or a hidden show does not start the list over, else a new one."""
        words = self._words
        start = self._start or self._read_at
        only_now = bool(words) and self._search_in == ON_NOW_ONLY
        held, listed = self._reading, self._narrowed(channels)
        if (held is not None and (held.start, held.words, held.only_now) == (start, words, only_now)
                and channels <= held.asked and listed <= held.channels):
            held.asked, held.channels = channels, listed
        else:
            more = self._last_start is not None and start <= self._last_start and not only_now
            held = self._reading = _Reading(start, words, channels, listed, start if more else None, only_now)
            if only_now:
                held.matching = {p.channel_db_id for p in self._found_on_now(channels, words)}
            elif words:
                self._submit_read(held, "matching", self._filtered_provider_ids(), channels, words,
                                  self._named(channels, words), starting=self._start)
        return held

    def _submit_read(self, reading: _Reading, what: str, *args, **kwargs) -> None:
        self._executor.submit(self._fetch_for, reading, what, args, kwargs)

    def _fetch_for(self, reading: _Reading, what: str, args: tuple, kwargs: dict) -> None:
        from streamselect.data.layer import Data
        guide = Data(self.db).guide
        read = {"matching": guide.channels_saying, "page": guide.later_page}[what]
        try:
            self._data_loaded.emit({"tab": "reading", "reading": reading, "what": what, "got": read(*args, **kwargs)})
        except Exception as e:
            logger.error(f"EpgView {what} fetch error: {e}")
            self._data_loaded.emit({"tab": "reading", "reading": reading, "what": what, "error": True})

    def _take_reading(self, payload: dict) -> None:
        reading = payload["reading"]
        if reading is not self._reading:
            return                                # another time or search since
        if payload.get("error"):
            reading.loading, reading.failed, reading.next = False, True, None
        elif payload["what"] == "matching":
            reading.matching, reading.times = payload["got"]["channels"], payload["got"]["times"]
        else:
            reading.loading, reading.next = False, payload["got"]["next"]
            reading.programs += payload["got"]["programs"]
        if self._on_now_only:
            return
        if self._guide_shown:
            if self._words:
                self._draw_guide(self._listed_channels(), reading)
                self._to_first_match()
            return
        fresh = payload["got"]["programs"] if payload["what"] == "page" and not payload.get("error") else None
        self._draw_by_time(self._listed_channels(), reading, fresh)
        QTimer.singleShot(0, self._read_on)       # what it brought may not fill the page

    def _read_on(self, *_args) -> None:
        """Read the next page of a list by time when the end of it is near."""
        reading = self._reading
        if (reading is None or reading.loading or reading.next is None or self._guide_shown or not self._by_time
                or not self.on_now_list.isVisible()):
            return
        bar = self.on_now_list.verticalScrollBar()
        if bar.value() < bar.maximum() - bar.pageStep():
            return
        reading.loading = True
        self._submit_read(reading, "page", self._filtered_provider_ids(), reading.channels, start=reading.next,
                          end=self._last_start, words=reading.words, at_least=_PAGE_SIZE,
                          named=self._named(reading.channels, reading.words) if reading.words else frozenset())

    def _narrowed(self, channels: set[str]) -> set[str]:
        """*channels* of the one region picked, or all of them."""
        if not self._only_region or self._regions_grouped:
            return channels
        hiding = GuideHidden.of(self.config)
        return {cid for cid in channels if self._country_code(cid, hiding) == self._only_region}

    def _found_on_now(self, channels: set[str], words: str) -> list:
        named = self._named(channels, words)
        return [p for p in self._on_now_programs if p.channel_db_id in channels and (
            p.channel_db_id in named or says(p.title or "", words) or says(p.description or "", words))]

    def _draw_by_time(self, channels: set[str], reading: _Reading, fresh: list | None = None) -> None:
        """The list by half hour. *fresh* is a page to add to what is drawn: pages are whole
        half hours, so the groups before it stay as they are."""
        hiding = GuideHidden.of(self.config)
        listed = reading.channels
        programmes = [p for p in (reading.programs if fresh is None else fresh) if p.channel_db_id in listed]
        with_now = bool(reading.words) and self._start is None
        if fresh is None and with_now:
            programmes = self._found_on_now(listed, reading.words) + programmes
        shown, hid, _placeholders = self._sift(programmes, hiding)
        groups = by_start(shown, self._read_at if with_now else None, self._guide_channel,
                          self.config.guide_channel_prefs, self._wanted(), lambda p: id(p) in hid, self._show_order, reading.words)
        self._on_now_groups = groups if fresh is None else self._on_now_groups + groups
        self._listed_regions = self._regions_of(
            channels if reading.matching is None else channels & reading.matching, hiding)
        count = sum(c.count for c in self._on_now_groups)
        if reading.failed:
            end = "The rest could not be read. Open the guide again to retry."
        elif reading.next is not None:
            end = "Reading more…"
        elif reading.only_now:
            end = f"{'That\'s every match' if count else f'Nothing matches “{reading.words}”'} on now. See later matches"
        elif reading.words:
            end = "That's every match" if count else f"Nothing matches “{reading.words}”" + (
                ", now or later" if with_now else " from then on")
        else:
            end = "That's the end of the guide" if count else "Nothing is listed from here on"
        self._end_rows = [GuideRow(END, GO_LATER if reading.only_now else (END, "note"), end)]
        self._draw_rows()
        self.on_now_hidden_check.setText("Show what I hid")
        said = f"{count:,}{'+' if reading.next is not None else ''} showing{'' if count == 1 else 's'}"
        self.on_now_stats.setText(f"{said} of “{reading.words}”{' on now' if reading.only_now else ''}" if reading.words else said)
        self.status_message.emit(f"EPG: {said}")

    def _regions_of(self, channels: set[str], hiding: GuideHidden) -> dict[str, int]:
        return dict(Counter(self._country_code(cid, hiding) for cid in channels))

    # ── the guide ──────────────────────────────────────────────────────────

    def _draw_guide(self, channels: set[str], reading: _Reading | None = None) -> None:
        """Every channel left, or those a search (*reading*) found, by region; their
        programmes are read as they come into view."""
        hiding = GuideHidden.of(self.config)
        words = reading.words if reading else ""
        if reading:
            if reading.matching is None and not reading.failed:
                self.on_now_stats.setText("Searching…")
                return
            channels = channels & (reading.matching or set())
        self.guide_empty.setVisible(not channels and bool(words))
        if words and not channels:
            self.guide_empty.setText("The search could not be read. Open the guide again to retry." if reading.failed else
                                     f"Nothing matches “{words}” on now. See later matches" if reading.only_now else
                                     f"Nothing matches “{words}”" + (", now or later" if self._start is None else " from then on"))
            self.guide_empty.setEnabled(reading.only_now)
        self._listed_regions = self._regions_of(channels, hiding)
        channels = self._narrowed(channels)
        grouped, regions = self._regions_grouped, {}
        for cid in channels:
            regions.setdefault(self._country_code(cid, hiding) if grouped else ON_NOW, []).append(cid)
        named = self._named(channels, words) if words else ()
        pinned, shut = set(self.config.epg_watchlist_channels), self.config.epg_filter_state.get(_COLLAPSED, {})
        order = self._channel_order()

        def row(cid: str) -> TimelineRow:
            blocks = self._guide_blocks.get(cid)
            return TimelineRow(self._guide_channel(cid), blocks or (), "reading" if blocks is None else "ok", cid in pinned,
                               named=cid in named)
        self.all_channels.set_groups([
            TimelineGroup(self._country_name(code) if grouped else "Every channel",
                          tuple(row(cid) for cid in sorted(regions[code], key=order)), name=code,
                          shut=grouped and bool(shut.get(code)))
            for code in self._in_region_order(regions)], words, reading.times if reading else None)
        self._draw_regions()
        self._mark_region(self.all_channels.group_at_top())
        said = f"{len(channels):,} channel{'' if len(channels) == 1 else 's'}"
        where = " on now" if reading and reading.only_now else " later" if self._start else ", now or later"
        self.on_now_stats.setText(f"{said} with “{words}”{where}" if words else said)
        self.status_message.emit(f"EPG: {said}")

    def _channel_order(self):
        """What the channels of a region are ordered by: the shows' orders, asked of what
        each channel has on now."""
        on_now = {p.channel_db_id: p for p in self._on_now_programs}
        order = self._show_order

        def key(cid: str) -> tuple:
            channel, p = self._guide_channel(cid), on_now.get(cid)
            first: tuple = ()
            if order == "ending":
                first = (p is None, p.stop_time if p else self._read_at)
            elif order == "started":
                first = (p is None, -p.start_time.timestamp() if p else 0)
            elif order == "quality":
                first = (-quality_tier_rank(channel.quality), not channel.verified)
            elif order == "watched":
                first = (-channel.play_count,)
            return (*first, channel.title.casefold(), cid)
        return key

    def _read_channels(self, channel_ids: list[str]) -> None:
        end = max(self._guide_end or self._read_at, self._read_at + app_tuning.span("guide_ahead"))
        self._executor.submit(self._fetch_channels, self._read_at, self._filtered_provider_ids(), channel_ids, end)

    def _fetch_channels(self, read_at: datetime, provider_ids: list[str], channel_ids: list[str], end: datetime) -> None:
        from streamselect.data.layer import Data
        try:
            got = Data(self.db).guide.programmes_on(provider_ids, channel_ids, read_at - TIMELINE_BACK, end,
                                                    app_tuning.span("guide_repeat"))
        except Exception as e:
            logger.error(f"EpgView guide fetch error: {e}")
            got = None
        self._data_loaded.emit({"tab": "guide_channels", "read_at": read_at, "programmes": got})

    def _take_guide_channels(self, payload: dict) -> None:
        if payload["read_at"] != self._read_at:
            return                                # the guide was read again since
        if payload["programmes"] is None:
            self.on_now_stats.setText("The guide could not be read. Open it again to retry.")
            return
        hiding, wanted = GuideHidden.of(self.config), self._wanted()
        blocks = {cid: blocks_of([p for p in programmes if self._showing_hidden
                                  or SHOW not in self._why_hidden(p.title, cid, hiding)], wanted)
                  for cid, programmes in payload["programmes"].items()}
        self._guide_blocks.update(blocks)
        self.all_channels.fill(blocks)
        if self._reading is not None and self._words and not self._reading.jumped:
            self._reading.jumped = True           # once: later reads come from scrolling down
            self._to_first_match()

    def _pin_from_guide(self, channel_id: str, on: bool) -> None:
        (self._watch_channel if on else self._unwatch_channel)(channel_id)
        self._draw_whats_on()

    def _collapse_channels(self, code: str, collapse: bool) -> None:
        if self._regions_grouped:
            self._remember_collapsed({code: collapse})
            self._draw_whats_on()

    def _guide_menu(self, row: TimelineRow, block, global_pos) -> None:
        items = [ProgrammeRef(row.channel.id, block.title, block.start, block.stop)] if block else None
        self.show_epg_channel_menu([row.channel.id], "epg_on_now", global_pos, items=items)
