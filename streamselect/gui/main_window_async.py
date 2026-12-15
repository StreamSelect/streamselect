"""_AsyncMixin — the window's one seam for background reads and writes.

Usage:

    token_ref = [0]   # one per logical query type (prevents stale results)

    def _load_something(self):
        self._run_data(
            lambda data: data.library.sports_breakdown(),
            self._on_breakdown_loaded,
            token_ref=self._my_token,
            on_error=self._on_breakdown_failed,
        )

    def _on_breakdown_loaded(self, rows):   # called on the main thread
        self._populate_list(rows)

The job is handed the data layer (``self.data``, docs/DB_LAYER_EVALUATION.md)
and returns plain data, never an ORM object. A write is the same call: the
area it uses opens and commits its own transaction (see ``_toggle_rating`` /
``_apply_favorite_toggle`` in ``main_window_favorites.py``).

Requires the host class to provide:
  - self.data        (the ``Data`` object)
  - self.executor    (ThreadPoolExecutor — a user's long-lived pool)
  - self.list_executor (the visible channel list's own lane; ``lane="list"``)
  - self._first_list_waiters (list, None once the first list came back)
  - self._query_result  (pyqtSignal(object) defined on the MainWindow class body)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from PyQt6.QtCore import QTimer
from loguru import logger

#: Work held for the first channel list still runs this long after launch if
#: no list ever comes back (a launch with nothing to list, a query that hangs).
_FIRST_LIST_WAIT_CAP_MS = 30_000


@dataclass
class _QueryResult:
    """Envelope that carries a query result (or failure) across the Qt thread boundary.

    On success ``error`` is None and ``data`` holds the query result. On failure
    ``error`` holds the exception and ``data`` is None; the main-thread slot routes
    it to ``on_error`` if provided.
    """
    on_result: Callable[[Any], None]
    data: Any
    token: int | None
    token_ref: list[int] | None
    on_error: Callable[[Exception], None] | None = None
    error: Exception | None = None
    lane: str = ""


class _AsyncMixin:
    """Provides _run_data / _on_query_result for MainWindow.

    Mixins define no __init__ and access host state via self.*.
    """

    def _run_data(
        self,
        fn: Callable,
        on_result: Callable[[Any], None],
        *,
        token_ref: list[int] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        lane: str = "",
    ) -> None:
        """Run ``fn(self.data)`` off the UI thread; deliver its plain result on the main thread.

        No session is opened here: the area ``fn`` calls opens (and, for a
        write, commits) its own.

        Args:
            fn: Called with the ``Data`` object in the worker thread. MUST
                return plain data only — no ORM objects (use DTOs).
            on_result: Called on the main thread with that data.
            token_ref: Optional mutable [int] counter for stale-result dropping:
                bumped before submit; a result whose token no longer matches
                is discarded.
            on_error: Called on the main thread with the exception if ``fn``
                raises. Callers that show a loading state must pass it, or the
                placeholder is never replaced (guarded by
                ``tests/test_run_query_has_an_error_branch.py``).
            lane: ``"list"`` runs on the channel list's own pool, so the list
                the user is looking at never waits behind launch work; its
                first result also releases :meth:`_after_first_list` work.
        """
        self._submit_job(lambda: fn(self.data), on_result, token_ref, on_error, lane)

    def _submit_job(self, job, on_result, token_ref, on_error, lane) -> None:
        """Run *job* on the pool and marshal its result or failure to the main thread.

        Once the window is closing (``_shutting_down``, set first in closeEvent)
        nothing is submitted: the executor is shut down during teardown, and a
        late caller (a background run finishing after close) would raise
        "cannot schedule new futures after shutdown" into the Qt event loop.
        """
        if self.__dict__.get("_shutting_down"):
            logger.debug("_run_data: window closing — job dropped")
            return
        if token_ref is not None:
            token_ref[0] += 1
        token = token_ref[0] if token_ref is not None else None

        def _worker() -> None:
            try:
                data = job()
            except Exception as exc:
                logger.exception("_run_data worker failed")
                # Always marshal back to the main thread so callers can clear any
                # loading/placeholder state (stale results are still dropped there).
                self._query_result.emit(_QueryResult(
                    on_result=on_result, data=None, token=token,
                    token_ref=token_ref, on_error=on_error, error=exc, lane=lane,
                ))
                return
            self._query_result.emit(_QueryResult(
                on_result=on_result, data=data, token=token, token_ref=token_ref, lane=lane,
            ))

        (self.list_executor if lane == "list" else self.executor).submit(_worker)

    def _on_query_result(self, result: _QueryResult) -> None:
        """Main-thread slot: drop stale results, then dispatch success or failure.

        A list-lane result, stale or not, also releases launch work held by
        :meth:`_after_first_list`: the list's query is done with the database.
        """
        try:
            if result.token_ref is not None and result.token_ref[0] != result.token:
                return
            if result.error is not None:
                if result.on_error is None:
                    return   # already logged in the worker; nothing more to deliver
                try:
                    result.on_error(result.error)
                except Exception:
                    logger.exception("_run_data on_error callback raised")
                return
            try:
                result.on_result(result.data)
            except Exception:
                logger.exception("_run_data on_result callback raised")
        finally:
            if result.lane == "list" and self._first_list_waiters is not None:
                self._note_first_list_shown()

    def _after_first_list(self, callback: Callable[[], None], delay_ms: int) -> None:
        """Run *callback* *delay_ms* after the first channel list comes back.

        Launch work that writes or scans the whole catalog (the guide refresh,
        the catalog check, the game finder) competed with the first list for
        the database: a restored search took 30 s instead of 7-10 (2026-12-09).
        """
        if self._first_list_waiters is None:
            QTimer.singleShot(delay_ms, callback)
            return
        if not self._first_list_waiters:
            cap = QTimer(self)
            cap.setSingleShot(True)
            cap.timeout.connect(self._note_first_list_shown)
            cap.timeout.connect(cap.deleteLater)
            cap.start(_FIRST_LIST_WAIT_CAP_MS)
        self._first_list_waiters.append((callback, delay_ms))

    def _note_first_list_shown(self) -> None:
        """Release everything :meth:`_after_first_list` held, once."""
        waiters, self._first_list_waiters = self._first_list_waiters, None
        if waiters is not None:
            from streamselect.gui import ui_phase
            logger.info("startup: first channel list {:.1f}s after launch",
                        ui_phase.since_launch_s())
        for callback, delay_ms in waiters or ():
            QTimer.singleShot(delay_ms, callback)
