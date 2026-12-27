"""Re-find stored games after the catalog or the guide changes, off the UI thread.

The run has its own process, waited for on one thread (the finder writes, and SQLite has one writer); a request that
arrives while a run is in flight sets a flag and runs once more afterwards, so
a burst of refreshes costs at most two runs and the last one sees everything.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from PyQt6.QtCore import QObject, pyqtSignal
from loguru import logger

from streamselect.core.games.worker import refresh_games_apart


class GameTracker(QObject):
    """Owns the game-finder worker; ``request()`` from any main-thread slot."""

    #: Emitted on the main thread after a run stored its games: league key -> Level 1 count.
    games_updated = pyqtSignal(object)
    #: Emitted when a run starts, so an open view can say it is looking rather than "0".
    finding_started = pyqtSignal()

    def __init__(self, db, parent=None, overrides=None):
        """*overrides*: returns the user's Sports settings (``Config.sport_settings_overrides``)
        for each run; None runs on the bundled defaults."""
        super().__init__(parent)
        self._db = db
        self._overrides = overrides or (lambda: None)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="games")
        self._lock = threading.Lock()
        self._running = False
        self._again = False
        self._closed = False
        self._process = None        # the run in flight (core/games/worker.py)
        self.has_run = False        # a run has finished this session

    @property
    def busy(self) -> bool:
        """A run is in flight (or queued to run again)."""
        return self._running

    def request(self, *_args) -> None:
        """Run the finder now, or once more after the run in flight."""
        with self._lock:
            if self._closed:
                return
            if self._running:
                self._again = True
                return
            self._running = True
        self.finding_started.emit()
        self._pool.submit(self._run)

    def request_first(self) -> None:
        """The launch run, unless one already ran or is running.

        The Sports view, open at launch, starts a run before the launch timer
        fires; a plain ``request()`` from the timer then queued a second run of
        the same listings straight after it (two back-to-back runs at every such
        launch, 2026-11-17).
        """
        with self._lock:
            if self.has_run or self._running:
                return
        self.request()

    def _hold(self, process) -> None:
        with self._lock:
            self._process = process
            closed = self._closed
        if closed:                  # shut down while it was starting
            process.terminate()

    def _run(self) -> None:
        while True:
            try:
                counts = refresh_games_apart(self._db, overrides=self._overrides(), started=self._hold)
                self.has_run = True
                if not self._closed:          # shut down mid-run: nobody left to tell
                    self.games_updated.emit(counts)
            except Exception:
                if self._closed:              # the database closed under the run
                    return
                logger.exception("Game finder run failed")
                self.games_updated.emit({})    # a view waiting on "finding" must not wait forever
            with self._lock:
                if not self._again or self._closed:
                    self._running = False
                    return
                self._again = False

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            process = self._process
        if process is not None:
            process.terminate()     # nothing to wait for: the next launch finds the games again
        self._pool.shutdown(wait=False, cancel_futures=True)
