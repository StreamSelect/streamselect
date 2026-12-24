"""SPORT-7/LIVE-1 — the catalog-refresh ticks and the live-refresh lane.

``_CatalogRefreshTickMixin`` is mixed into :class:`~streamselect.gui.main_window.MainWindow`
(main_window.py's class bases), same shape as every other ``main_window_*.py``
mixin: its methods read/write ``self.*`` attributes MainWindow's
``__init__``/``setup_ui`` already establish (``self.db``, ``self._run_data``,
``self.refresh_queue_manager``, ``self.player_manager``, ``self.config``).

Split out of ``main_window_providers.py`` rather than added there because that
file is baseline-pinned at its debt-ratchet ceiling
(``tests/code_health_baseline.json``) — the project rules: "a pinned file at its
ceiling means extract to a cohesive new module, not rebaseline." Only a
single delegating call (``self._mark_catalog_refreshed(provider_id, kind)``)
lives in ``_ProviderMixin._on_queue_refresh_finished``; everything else is
here.

Two ticks live here:

* SPORT-7's hourly full-catalog tick (``_maybe_auto_refresh_catalogs``) — a
  per-source opt-in ``refresh_schedule``, unchanged by LIVE-1.
* LIVE-1's 5-minute live-only lane (``_maybe_live_refresh_tick``) — a single
  GLOBAL ``config.live_refresh_mode`` setting, always enqueuing
  ``kind="live_only"`` rather than the full multi-minute refresh.

The Sports and Events views that used to trigger ``_on_sports_refresh_stale_requested``
and ``_maybe_live_refresh_on_view_open`` on open/refresh-click were retired
(user direction: live sports channels stay in search/browse, wearing the
live flag, rather than a dedicated surface). Both hooks were deleted in
dead-code sweep B (the design notes row D43): neither ever gained another
caller. The Settings option that drove them went too, with a one-time config
migration for anyone who had chosen it (``catalog_refresh.
RETIRED_LIVE_REFRESH_MODES``, the design notes row D47) — so the only
live-refresh trigger left is the interval tick below.

Every due-ness decision is a pure function in ``core/catalog_refresh.py`` —
this module is orchestration only (offloading the DB read, resolving
currently-streaming providers, calling ``refresh_queue_manager.enqueue``),
per DR-0007 (engine <- control <- view).
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QTimer
from loguru import logger

from streamselect.core.catalog_refresh import (
    LIVE_REFRESH_INTERVALS,
    catalog_refresh_due,
    live_refresh_due,
)
from streamselect.gui.event_alert_notifier import EventAlertNotifier
from streamselect.gui.game_tracker import GAME_TRACKER_LAUNCH_DELAY_MS, GameTracker

#: Hourly tick interval, in milliseconds — see _maybe_auto_refresh_catalogs.
CATALOG_REFRESH_TICK_MS = 60 * 60 * 1000

#: LIVE-1's live-refresh lane tick interval, in milliseconds. Much finer than
#: the hourly full-catalog tick above: the shortest interval mode is 15
#: minutes, so an hourly granularity would miss it entirely.
LIVE_REFRESH_TICK_MS = 5 * 60 * 1000


class _CatalogRefreshTickMixin:
    """Fires the existing serial refresh queue from a source's opted-in
    ``refresh_schedule`` (SPORT-7) and from the global live-refresh rate
    (LIVE-1).
    """

    def _init_catalog_refresh_tick(self) -> None:
        """Construct both auto-refresh QTimers and register their cleanup.

        Called once from ``MainWindow.__init__``, after ``refresh_queue_manager``
        exists. The one-time launch check is a separate ``QTimer.singleShot``
        in ``_start_deferred_fetches`` (needs channels loaded first).
        """
        self._catalog_refresh_timer = QTimer(self)
        self._catalog_refresh_timer.timeout.connect(
            lambda: self._maybe_auto_refresh_catalogs(at_launch=False)
        )
        self._catalog_refresh_timer.start(CATALOG_REFRESH_TICK_MS)
        self._register_cleanable(
            "catalog_refresh_timer", self._catalog_refresh_timer.stop
        )

        # LIVE-1's live-refresh lane — finer granularity than the hourly tick
        # above because its shortest interval mode is 15 minutes.
        self._live_refresh_timer = QTimer(self)
        self._live_refresh_timer.timeout.connect(self._maybe_live_refresh_tick)
        self._live_refresh_timer.start(LIVE_REFRESH_TICK_MS)
        self._register_cleanable(
            "live_refresh_timer", self._live_refresh_timer.stop
        )

        # Games (two sides + a start) are re-found from the stored listings
        # whenever they change: a drained refresh queue or a guide refresh.
        self.game_tracker = GameTracker(
            self.db, parent=self, overrides=lambda: dict(self.config.sport_settings_overrides))
        # After an update that moved a Sports default the user had set: ask, once.
        QTimer.singleShot(2000, self.maybe_offer_improved_defaults)
        self._register_cleanable("game_tracker", self.game_tracker.shutdown)
        self.refresh_queue_manager.all_refreshes_finished.connect(self.game_tracker.request)
        self.epg_manager.refresh_finished.connect(self.game_tracker.request)
        self._after_first_list(self.game_tracker.request_first, GAME_TRACKER_LAUNCH_DELAY_MS)
        # Newly found games can match an event alert: the Watch Alerts Sports group re-reads.
        self.game_tracker.games_updated.connect(lambda _counts: self._refresh_sports_alerts())
        # Event alerts set with the Sports bell: notify before and at the start (SV-Q43).
        self.event_alert_notifier = EventAlertNotifier(self, self.play_channel_by_id, parent=self)
        self._register_cleanable("event_alert_notifier", self.event_alert_notifier.shutdown)
        self.event_alert_notifier.start()
        # New games stored: _refresh_sports_alerts (connected above) checks alerts now too.
        # The tray reads the notifier's alerted games, so it is built after it.
        self._setup_tray()

    def _mark_catalog_refreshed(self, provider_id: str | None, kind: str = "full") -> None:
        """Stamp the refresh timestamp(s) on a SUCCESSFUL refresh (SPORT-7/LIVE-1).

        ``kind="live_only"`` stamps only ``last_live_refresh_at``;
        ``kind="full"`` (default) stamps BOTH ``last_live_refresh_at`` and
        ``last_catalog_refresh_at`` — a full refresh includes the live half
        by definition. Called only from
        ``_ProviderMixin._on_queue_refresh_finished``'s success branch — never
        on failure, so a source that just failed a refresh isn't treated as
        freshly current by either tick or the banner. No-ops on a falsy
        *provider_id* (defensive; the queue manager always supplies one).
        """
        if not provider_id:
            return
        failures = self._auto_refresh_failures()
        failures.pop((provider_id, kind), None)
        if kind == "full":   # a full refresh includes the live half
            failures.pop((provider_id, "live_only"), None)
        self.data.sources.mark_refreshed(provider_id, kind)

    def _auto_refresh_failures(self) -> dict[tuple[str, str], datetime]:
        """(provider_id, kind) -> when that refresh last FAILED, this session.

        Read through ``__dict__`` so a host built without
        ``_init_catalog_refresh_tick`` (test skeletons) still works.
        """
        return self.__dict__.setdefault("_auto_refresh_failed_at", {})

    def _note_refresh_failed(self, provider_id: str | None, kind: str = "full") -> None:
        """Record a failed refresh so the timers wait a full interval before retrying.

        Only success stamps ``last_*_refresh_at``, so a source that kept
        failing stayed "overdue" and the 5-minute live tick re-ran it on
        every tick: one morning (2026-12-24) a source answering with 0 live
        channels was refreshed 12 times an hour for five hours, each run
        ~34 s of re-processing plus a full game-finder pass, and the UI
        stalled throughout. A failure now counts as an attempt.
        """
        if provider_id:
            self._auto_refresh_failures()[(provider_id, kind)] = datetime.now()

    def _last_attempt(self, provider_id: str, kind: str,
                      last_success: datetime | None) -> datetime | None:
        """The later of *last_success* and this session's last failure of *kind*."""
        failed = self._auto_refresh_failures().get((provider_id, kind))
        if failed is None:
            return last_success
        return failed if last_success is None or failed > last_success else last_success

    def _currently_streaming_provider_ids(self) -> set[str]:
        """provider_ids with a live mpv instance right now.

        The refresh path is not enrolled in ``ConnectionAccountant``, so
        taking a one-connection provider's slot mid-stream would kill
        playback — a provider in this set is skipped by the tick and simply
        retried on the next pass.
        """
        player_manager = self.__dict__.get("player_manager")
        if player_manager is None:
            return set()
        ids: set[str] = set()
        for key in player_manager.active_keys():
            provider_id = player_manager.provider_for_key(key)
            if provider_id:
                ids.add(provider_id)
        return ids

    def _maybe_auto_refresh_catalogs(self, *, at_launch: bool) -> None:
        """The SPORT-7 tick: enqueue every ACTIVE provider whose
        ``refresh_schedule`` says a catalog refresh is due right now.

        Called from an hourly ``QTimer`` (``at_launch=False``, wired in
        ``main_window.py``) and once at launch (``at_launch=True``, from
        ``_start_deferred_fetches``) — see
        :func:`streamselect.core.catalog_refresh.catalog_refresh_due` for the
        due-ness rule, including why "On App Launch" fires only from the
        launch call. Always a BULK COMPLETE source refresh through
        ``refresh_queue_manager.enqueue`` — never per-category polling
        (user report) — and never a provider that is CURRENTLY
        STREAMING (see :meth:`_currently_streaming_provider_ids`).
        """
        def query(data):
            return data.sources.refresh_schedule_rows()

        def on_result(rows) -> None:
            if not rows or not hasattr(self, "refresh_queue_manager"):
                return
            now = datetime.now()
            streaming = self._currently_streaming_provider_ids()
            for provider_id, name, schedule, effective in rows:
                last = self._last_attempt(provider_id, "full", effective)
                if not catalog_refresh_due(schedule, last, now, at_launch=at_launch):
                    continue
                if provider_id in streaming:
                    logger.info(
                        "catalog auto-refresh: skipping {!r} — currently streaming", name,
                    )
                    continue
                if self.refresh_queue_manager.is_queued_or_running(provider_id):
                    continue
                logger.info(
                    "catalog auto-refresh: enqueuing {!r} (schedule={!r}, last refresh {})",
                    name, schedule, effective,
                )
                self.refresh_queue_manager.enqueue(provider_id, name, kind="full")

        self._run_data(query, on_result, on_error=lambda exc: None)

    def _maybe_live_refresh_tick(self) -> None:
        """LIVE-1's 5-minute lane: enqueue a live-only refresh for every
        ACTIVE provider when ``config.live_refresh_mode`` is an interval
        ("15m"/"30m"/"1h"/"3h") and that provider's ``last_live_refresh_at``
        is older than it. "manual" never fires from here, nor does any value
        that is not one of the four intervals.
        """
        mode = getattr(self.config, "live_refresh_mode", "manual")
        if mode not in LIVE_REFRESH_INTERVALS:
            return
        now = datetime.now()

        def on_result(rows) -> None:
            rows = [(pid, name, self._last_attempt(pid, "live_only", last))
                    for pid, name, last in rows or ()]
            self._enqueue_due_live_sources(
                rows, lambda last: live_refresh_due(mode, last, now)
            )

        self._run_data(lambda data: data.sources.live_refresh_rows(), on_result,
                       on_error=lambda exc: None)

    def _enqueue_due_live_sources(self, rows, is_due) -> None:
        """Shared enqueue loop for the live-refresh lane: skip
        currently-streaming and already-queued/running sources, enqueue
        ``kind="live_only"`` for the rest.

        Args:
            rows: ``(provider_id, name, last_live_refresh_at)`` tuples from
                ``get_active_providers_live_refresh``.
            is_due: Callable taking ``last_live_refresh_at`` and returning
                whether that provider is due right now — the caller supplies
                ``live_refresh_due`` pre-bound to its own mode.
        """
        if not rows or not hasattr(self, "refresh_queue_manager"):
            return
        streaming = self._currently_streaming_provider_ids()
        for provider_id, name, last_live in rows:
            if not is_due(last_live):
                continue
            if provider_id in streaming:
                logger.info(
                    "live-refresh: skipping {!r} — currently streaming", name,
                )
                continue
            if self.refresh_queue_manager.is_queued_or_running(provider_id):
                continue
            logger.info("live-refresh: enqueuing {!r} (live-only)", name)
            self.refresh_queue_manager.enqueue(provider_id, name, kind="live_only")
