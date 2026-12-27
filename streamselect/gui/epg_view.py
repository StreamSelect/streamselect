"""The Guide view: what you watch for, what is on now, and the schedule.

Four tabs, each its own mixin (``epg_channels_mixin``, ``epg_watchlist_mixin``,
``epg_on_now_mixin``, ``epg_browse_mixin``). ``epg_hidden_mixin`` is what the last two share
about hiding, ``epg_regions_mixin`` On Now's regions.
"""

from __future__ import annotations

import html as _html

from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from streamselect.core import watchlist
from streamselect.data.layer import Data
from streamselect.gui.content_view import ContentView
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import theme as _theme
from streamselect.core.epg_utils import (
    epg_is_stale as _epg_is_stale,
    now_utc as _now_utc,
    fmt_guide_day as _fmt_guide_day,
)
from streamselect.gui import icon_utils as _icon_utils

from streamselect.gui.epg_browse_mixin import _EpgBrowseMixin
from streamselect.gui.epg_channels_mixin import _EpgChannelsMixin
from streamselect.gui.epg_on_now_mixin import _EpgOnNowMixin
from streamselect.gui.epg_watchlist_mixin import _EpgWatchlistMixin

#: Where ``epg_filter_state`` keeps the tab last looked at, by its name.
_LAST_TAB = "tab"

#: The tabs, in order: each is its place in the tab bar and in the stack.
MY_CHANNELS, WATCHLIST, ON_NOW, BROWSE = range(4)
TABS = (("series", "My Channels", "What is on the channels you pinned, like and play most"),
        ("watchlist", "Watchlist", "The shows you watch for, and when they are on"),
        ("live", "On Now", "Every show on now, by region"),
        ("epg", "Browse", "The schedule, by time"))


def epg_empty_state(readiness: dict, programme_count: int) -> tuple[str, str]:
    """Explain WHY the guide is empty, and what to do about it.

    ``get_epg_active_provider_ids()`` returning nothing collapsed four very
    different situations into one flat "No EPG sources" (task an earlier change): a user with
    no sources at all, one whose sources carry no guide URL, one who switched
    EPG off, and one who is fully configured but hasn't fetched yet. Only the
    last is a "press Refresh" situation; the others need different actions, and
    two of them aren't problems at all.

    Pure so the wording is testable without a database or a Qt view.

    Args:
        readiness: ``ProviderRepository.get_epg_readiness()`` output.
        programme_count: Rows currently stored in the EPG table.

    Returns:
        ``(headline, hint)``. Both are ``""`` when the guide has data and there
        is nothing to explain. The EPG chip stays enabled in every case (user
        call) — this is an explanation, never a reason to disable navigation.
    """
    total = readiness.get("total", 0)
    with_url = readiness.get("with_url", 0)
    enabled = readiness.get("enabled", 0)
    eligible = readiness.get("eligible", 0)

    if programme_count > 0:
        return "", ""
    if total == 0:
        return (
            "No sources yet",
            "Add a source and the guide will fill in from it.",
        )
    if eligible == 0 and enabled == 0:
        return (
            "TV guide is turned off",
            "Turn it on per source in Sources → pick a source → EPG.",
        )
    if eligible == 0 and with_url == 0:
        return (
            "No guide available from your sources",
            "None of your sources published a guide URL. You can supply your "
            "own XMLTV URL in Sources → pick a source → EPG.",
        )
    if eligible == 0:
        return (
            "TV guide is not set up",
            "Check Sources → pick a source → EPG — it needs both a guide URL "
            "and the EPG switch turned on.",
        )
    return (
        "Guide not downloaded yet",
        "Your sources are ready — use Refresh Guide to fetch the listings.",
    )


class EpgView(_EpgChannelsMixin, _EpgWatchlistMixin, _EpgOnNowMixin, _EpgBrowseMixin, ContentView):
    """See the module docstring."""

    play_channel_requested = pyqtSignal(object)  # ChannelDB
    watchlist_changed = pyqtSignal()             # patterns or channels modified
    # Source-freshness status (text, tooltip). The status text does NOT live in
    # the EPG view — the host mirrors it onto the "###,### EPG programmes" stats
    # line (right-aligned) so status + count read as one strip. Emitted whenever
    # _update_status_label recomputes (on_activate, _on_epg_refreshed).
    epg_status_changed = pyqtSignal(str, str)    # (status text, tooltip)
    # "Show all in Search" clicked on a watchlist card — MainWindow connects this
    # to the existing search_for_title(title) seam (main_window_favorites.py),
    # which switches to the channel list, enables the Search chip, and pre-fills
    # the query with the watchlist pattern.
    search_requested = pyqtSignal(str)           # pattern

    # Internal thread-safe signals
    _data_loaded = pyqtSignal(object)  # payload dict keyed by tab

    def __init__(self, config, db, epg_manager, parent: Optional[QWidget] = None) -> None:
        super().__init__(config, parent)
        self.db = db
        self.epg_manager = epg_manager
        # The pool itself is created lazily by the _executor property below,
        # so on_deactivate can dispose it and re-entering the view revives it.
        self._provider_ids: list[str] = []
        self._init_channel_maps()   # gui/epg_channel_maps.py
        # channel_db_ids carrying a globally-excluded content_type tag (AI Generated,
        # AI Voiceover). Resolved off-thread in _fetch_on_now; dropped in _render_on_now.
        self._on_now_excluded_ct_ids: set[str] = set()
        self._on_now_exempt_ids: set[str] = set()

        self._setup_ui()
        self._data_loaded.connect(self._on_data_loaded)

        # Once a minute while visible: On Now is read again, the others move along.
        self._live_refresh_timer = QTimer(self)
        self._live_refresh_timer.setInterval(60_000)
        self._live_refresh_timer.timeout.connect(self._on_live_timer_tick)

        # Connect EPG manager signals
        self.epg_manager.refresh_finished.connect(self._on_epg_refreshed)

    # ------------------------------------------------------------------
    # UI setup
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ─────────────────────────────────────────────────────
        # A single row: the tab bar owns the full header width so every tab fits
        # without a ‹ › overflow-scroll state.  The source-freshness status text +
        # Refresh button do NOT live here — the host renders them right-aligned on
        # the "###,### EPG programmes" stats line (status via the epg_status_changed
        # signal; Refresh wired to _on_force_refresh).
        header_widget = QWidget()
        header_widget.setObjectName("epgHeader")
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(12, 8, 12, 8)
        header_layout.setSpacing(8)

        self.tab_bar = QTabBar()
        for i, (role, text, tip) in enumerate(TABS):
            self.tab_bar.addTab(_icon_utils.role_icon(role), text)
            self.tab_bar.setTabToolTip(i, tip)
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        header_layout.addWidget(self.tab_bar)
        header_layout.addStretch()

        root.addWidget(header_widget)

        # Thin separator
        self._header_sep = QFrame()
        self._header_sep.setFrameShape(QFrame.Shape.HLine)
        _theme.style_fn(self._header_sep, lambda: f"border: none; border-top: 1px solid {_theme.COLOR_LINE};")
        root.addWidget(self._header_sep)

        # ── Stale-EPG notice ────────────────────────────────────────────
        # Surfaces sources whose provider feed serves out-of-date guide data, so an
        # empty On Now reads as "provider's guide is stale" rather than "EPG is broken".
        self._stale_epg_notice = QLabel("")
        self._stale_epg_notice.setTextFormat(Qt.TextFormat.RichText)   # leads with an inline icon
        self._stale_epg_notice.setWordWrap(True)
        _theme.style(self._stale_epg_notice, "EPG_STALE_NOTICE")
        self._stale_epg_notice.setContentsMargins(12, 6, 12, 6)
        self._stale_epg_notice.hide()
        root.addWidget(self._stale_epg_notice)

        # ── Stacked content area ────────────────────────────────────────
        self.stack = QStackedWidget()
        root.addWidget(self.stack)

        self._build_channels_tab()
        self._build_watchlist_tab()
        self._build_on_now_tab()
        self._build_browse_tab()

    def _refresh_stale_epg_notice(self) -> None:
        """Show/hide the banner listing active sources whose EPG guide data is stale."""
        stale = Data(self.db).guide.stale_sources()
        if not stale:
            self._stale_epg_notice.hide()
            return
        parts = []
        for _id, name, data_end in stale:
            parts.append(f"{name} (guide ends {_fmt_guide_day(data_end)})")
        self._stale_epg_notice.setText(
            f"{_icon_utils.role_html('warning')}&nbsp; Stale guide data — these sources' "
            f"providers aren't supplying current EPG, so they won't show in On Now: "
            + _html.escape("; ".join(parts), quote=False)
        )
        self._stale_epg_notice.show()

    def on_activate(self) -> None:
        """Called when the EPG chip is clicked and view becomes visible."""
        self._load_provider_ids()
        self._refresh_stale_epg_notice()
        self._update_status_label()
        # Re-resolve the Browse start anchors ("Now"/"Tonight"/…) against the current
        # clock so their labels and floored datetimes stay fresh across the session.
        self._refresh_browse_anchors()
        # The Phase-2 timeline scrubber handle snaps back to NOW each time Browse is
        # (re)opened; the next Browse configure consumes this flag.
        self._scrubber_reset_to_now = True

        # Rows follow the size chosen for the search list, which may have changed since.
        self.on_now_list.set_density(self.config.channel_list_density)

        self.tab_bar.blockSignals(True)
        self.tab_bar.setCurrentIndex(self._tab_to_open())
        self.tab_bar.blockSignals(False)
        self.stack.setCurrentIndex(self.tab_bar.currentIndex())

        self._reload_all()
        self.epg_manager.refresh_all_if_needed()
        # Relink fixes partial-match gaps without a network fetch. Matching every
        # channel takes seconds, so it runs only when a guide, a channel list or a
        # matching setting changed since the last one.  refresh_finished is emitted per changed
        # provider so _on_epg_refreshed calls _reload_all() automatically.
        self.epg_manager.relink_if_changed()
        self._live_refresh_timer.start()

    def _tab_to_open(self) -> int:
        """The one last looked at. The first time: your channels when you have pinned one or
        watch for something, else On Now, which is never empty."""
        names = [name for _role, name, _tip in TABS]
        last = self.config.epg_filter_state.get(_LAST_TAB)
        if last in names:
            return names.index(last)
        return MY_CHANNELS if self.config.epg_watchlist_channels or watchlist.count(self.config) else ON_NOW

    @property
    def _executor(self) -> ThreadPoolExecutor:
        """The view's worker pool, created on first use and after disposal.

        A property rather than a plain attribute because ``on_deactivate`` has
        to be able to DISPOSE of the pool — a shut-down executor raises
        ``RuntimeError: cannot schedule new futures after shutdown`` on the
        next submit, so stopping it on the way out would otherwise break
        re-entering the view.

        Six ``self._executor.submit(...)`` call sites across four mixins keep
        working unchanged; rewriting each of them to ask for a live pool is
        exactly the per-call-site enumeration this codebase keeps paying for.
        """
        executor = self.__dict__.get("_executor_pool")
        if executor is None:
            executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="EpgView")
            self.__dict__["_executor_pool"] = executor
        return executor

    @_executor.setter
    def _executor(self, executor) -> None:
        """Allow assignment, which several tests use to inject a fake pool.

        Turning the attribute into a property would otherwise raise
        ``AttributeError: property '_executor' has no setter`` at every
        ``view._executor = FakeExecutor()`` — nine of them, none of which are
        doing anything wrong.
        """
        self.__dict__["_executor_pool"] = executor

    def _dispose_executor(self) -> None:
        """Stop the pool and forget it, so the property builds a fresh one."""
        executor = self.__dict__.pop("_executor_pool", None)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    def on_deactivate(self) -> None:
        """Stop the timer AND the owned pool.

        The pool was stopped only by ``closeEvent``, which Qt never calls for a
        child widget sitting in the main window's layout — closing a window
        does not close its children. So ``EpgView_0`` outlived both the view
        switch and the window: measured alive after ``win.close()``.

        ``PreferencesView.on_deactivate`` has done exactly this since an earlier change;
        this is the same view-owns-its-pool rule, applied to the view that was
        missed. A thread still running while the objects it touches are
        destroyed is what aborts the process on quit.
        """
        self._live_refresh_timer.stop()
        self.region_picker.set_editing(False)
        self._dispose_executor()

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    def _load_provider_ids(self) -> None:
        # The readiness is kept alongside the ids so the empty state can explain
        # WHY it is empty rather than only that it is.
        self._provider_ids, self._epg_readiness = Data(self.db).guide.guide_sources()

    def _reload_all(self) -> None:
        (self._reload_your_channels, self._reload_watchlist, self._reload_on_now,
         self._reload_browse)[self.tab_bar.currentIndex()]()

    def _on_data_loaded(self, payload: dict) -> None:
        """Main-thread slot: hand a read to the tab it is for."""
        tab = payload["tab"]
        if tab == "watchlist":
            self._take_watchlist(payload)
        elif tab == "channels":
            self._take_your_channels(payload)
        elif tab == "on_now":
            if payload.get("error"):
                self._on_now_failed()
            else:
                self._render_on_now(payload["programs"], payload.get("plays"))
        elif tab == "browse":
            self._take_browse_page(payload)

    def _redraw_guide(self) -> None:
        """What you hid changed: On Now from what it holds, Browse read again (it pages
        past what is hidden) if it is the one on screen; opening it reads it anyway."""
        if self._on_now_programs:
            self._apply_on_now_filters()
        if self.tab_bar.currentIndex() == BROWSE:
            self._reload_browse()

    def settings_changed(self) -> None:
        """Settings can change the words that hide a programme."""
        if self.isVisible():
            self._redraw_guide()

    def _on_live_timer_tick(self) -> None:
        """60-second timer: refresh the tab on screen — On Now, or the others from what they hold.

        Only the tab on screen: refreshing On Now behind another tab ran its
        10-15 s query and rebuilt every row on the UI thread once a minute for
        nobody (measured 40-60% CPU bursts on the Watchlist tab, 2026-11-16).
        Switching tabs reloads the tab it lands on (``_on_tab_changed``).
        """
        tab = self.tab_bar.currentIndex()
        if tab == ON_NOW:
            self._reload_on_now()
        elif tab == WATCHLIST:
            self._watching_tick()
        elif tab == MY_CHANNELS:
            self.timeline.update()         # the now line moves along

    def _filtered_provider_ids(self) -> list[str]:
        return self._provider_ids

    # ------------------------------------------------------------------
    # Interaction handlers
    # ------------------------------------------------------------------

    def _on_tab_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.config.epg_filter_state[_LAST_TAB] = TABS[index][1]
        _cfgsave.save_soon(self)
        self._reload_all()

    def _host(self):
        """Return the MainWindow host (Qt top-level parent) for delegating core actions."""
        return self.window()

    def _recording_progress_rows(self) -> list:
        """``RecordingManager.progress()``, read for a populate pass (REC-2).

        ``EpgView`` holds no ``RecordingManager`` itself — ``MainWindow`` does
        — so this checks ``self.recording_manager`` first (a test double can
        set that directly, the same way it seeds ``self._channel_quality_map``
        and friends) and falls back to ``self._host().recording_manager``,
        mirroring how ``add_record_programme_handler`` already delegates
        scheduling through the resolved host. Empty on any lookup failure: a
        host running ``EpgView`` standalone renders the plain record glyph
        rather than raising — the same tolerance
        ``_refresh_transfer_sections`` already gives ``sidebar_sections``,
        which may not exist yet either.
        """
        manager = getattr(self, "recording_manager", None)
        if manager is None:
            host_fn = getattr(self, "_host", None)
            host = host_fn() if host_fn else None
            manager = getattr(host, "recording_manager", None)
        return manager.progress() if manager is not None else []

    def refresh_recording_indicators(self, progress_rows: list) -> None:
        """Bring the record marks of On Now or Browse, whichever is on screen, up to date.

        Pushed by ``MainWindow._refresh_transfer_sections`` with the SAME
        ``RecordingManager.progress()`` snapshot it reads for the Recordings
        sidebar section — one query per tick, not one per consumer.
        """
        from streamselect.gui.epg_browse_mixin import _SEPARATOR_ROLE
        from streamselect.gui.epg_widgets import refresh_rec_column

        now = _now_utc()
        if self.on_now_list.isVisible():
            self.on_now_list.set_recordings(progress_rows)
        refresh_rec_column(self.browse_list, 6, progress_rows, now,
                            separator_role=_SEPARATOR_ROLE)

    def _on_search_changed(self, _: str) -> None:
        self._reload_browse()

    def _save_epg_sort(self, tab: str, col: int, order: Qt.SortOrder) -> None:
        self.config.epg_filter_state[f"{tab}_sort_col"] = col
        self.config.epg_filter_state[f"{tab}_sort_order"] = int(order.value)
        _cfgsave.save_soon(self)

    def _on_force_refresh(self) -> None:
        for pid in self._provider_ids:
            self.epg_manager.force_refresh_provider(pid)

    def _on_epg_refreshed(self, provider_id: str, count: int) -> None:
        if provider_id in self._provider_ids:
            self._update_status_label()
            self._reload_all()

    def _epg_source_info(self) -> dict[str, tuple[str, object]]:
        """Return ``{provider_id: (name, epg_data_end)}`` for the active EPG sources.

        One query — feeds the header label/tooltip detail without a session per
        provider. ``epg_data_end`` is UTC-naive; staleness is decided by the
        canonical :func:`epg_utils.epg_is_stale`, never an inline comparison.
        """
        if not self._provider_ids:
            return {}
        return Data(self.db).guide.guide_ends(self._provider_ids)

    def _update_status_label(self) -> None:
        """EPG source status: source names + freshness/staleness (flagged c3e1aaf3).

        Compact label (single source → its freshness; multiple → "N sources" plus a
        stale count when any guide is stale) with a per-source tooltip naming each
        source and its freshness via the ``EpgManager.get_status_text`` chokepoint.
        The text does not live in the view — it is emitted via ``epg_status_changed``
        so the host renders it on the "###,### EPG programmes" stats line.
        """
        if not self._provider_ids:
            # Say WHICH of the several "no EPG" situations this is, and what to
            # do — "No EPG sources" was accurate and useless.
            headline, hint = epg_empty_state(
                getattr(self, "_epg_readiness", {}) or {}, 0
            )
            self.epg_status_changed.emit(headline or "No EPG sources", hint)
            return

        info = self._epg_source_info()
        lines: list[str] = []
        stale_count = 0
        for pid in self._provider_ids:
            name, end = info.get(pid, (pid, None))
            status = self.epg_manager.get_status_text(pid)
            if _epg_is_stale(end):
                stale_count += 1
                lines.append(f"{name}: {status}  (stale)")
            else:
                lines.append(f"{name}: {status}")
        tooltip = "\n".join(lines)

        if len(self._provider_ids) == 1:
            pid = self._provider_ids[0]
            name, _end = info.get(pid, (pid, None))
            text = f"{name} · {self.epg_manager.get_status_text(pid)}"
        else:
            suffix = f" · {stale_count} stale" if stale_count else ""
            text = f"{len(self._provider_ids)} sources{suffix}"
        self.epg_status_changed.emit(text, tooltip)

    # ── Watchlist management ───────────────────────────────────────────

    def _prompt_track(self, default_text: str) -> None:
        from PyQt6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(
            self, "Track show",
            "Add watchlist pattern — edit to a keyword for broader matching:",
            text=default_text,
        )
        if ok and text.strip():
            self._add_pattern(text.strip())

    def _watch_channel(self, channel_db_id: str) -> None:
        if channel_db_id not in self.config.epg_watchlist_channels:
            self.config.epg_watchlist_channels.append(channel_db_id)
            _cfgsave.save_soon(self)
            self.watchlist_changed.emit()
            self._reload_your_channels()

    def _unwatch_channel(self, channel_db_id: str) -> None:
        if channel_db_id in self.config.epg_watchlist_channels:
            self.config.epg_watchlist_channels.remove(channel_db_id)
            _cfgsave.save_soon(self)
            self.watchlist_changed.emit()
            self._reload_your_channels()

    # ── Playback ───────────────────────────────────────────────────────

    def _play_channel(self, channel_db_id: str | None) -> None:
        if not channel_db_id:
            return
        channel = Data(self.db).channels.playable(channel_db_id)
        if channel:
            self.play_channel_requested.emit(channel)

    def _emit_channel_selected(self, channel_db_id: str | None) -> None:
        if not channel_db_id:
            return
        channel = Data(self.db).channels.playable(channel_db_id)
        if channel:
            self.channel_selected.emit(channel)

    def closeEvent(self, event) -> None:
        # Via _dispose_executor so this does not CREATE a pool through the
        # property just to shut it down. Qt does not call this for a child
        # widget anyway — on_deactivate is the path that actually runs.
        self._dispose_executor()
        super().closeEvent(event)

