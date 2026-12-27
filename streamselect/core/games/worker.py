"""The game finder, run in its own short-lived process.

Why a process: the finder is seconds of pure Python, and Python runs one thread at a
time, so in the app every small step of drawing waited behind it. The Sports page took
2.7 s to open beside a run and 0.4 s without one (measured 2026-12-26). The refresh
worker (``core/refresh_worker.py``) is the same idea for a source's channel list.
"""

from __future__ import annotations

import multiprocessing
import os
from typing import Callable, Mapping, Optional


def _run(request: dict, conn) -> None:
    """Child-process entry: one finder run; sends ``(counts, None)`` or ``(None, reason)``."""
    from loguru import logger

    from streamselect.core.app_logging import configure_logging

    configure_logging(request["log_file"])
    if hasattr(os, "nice"):
        os.nice(10)                 # the app, and what is playing, come first
    outcome: tuple = (None, "the finder ended without a result")
    db = None
    try:
        from streamselect.core import app_tuning, sports_catalog
        from streamselect.core.games.store import refresh_games
        from streamselect.data.layer import open_database

        app_tuning.use(request["tuning"])
        sports_catalog.use_own(request["own_leagues"])
        db = open_database(request["db_url"])
        outcome = (refresh_games(db, overrides=request["overrides"]), None)
    except Exception as exc:        # reported, never raised: the window must hear the end
        logger.exception("Game finder run failed")
        outcome = (None, str(exc))
    finally:
        try:
            conn.send(outcome)
        finally:
            conn.close()
            if db is not None:
                db.engine.dispose()


def refresh_games_apart(db, overrides: Optional[Mapping] = None,
                        started: Callable[[object], None] = lambda _process: None) -> dict[str, int]:
    """:func:`~streamselect.core.games.store.refresh_games` in a child process; blocks until
    it ends, so call it off the UI thread. *started* is handed the process, so a caller
    that is closing can end it: a run cut short loses only the league being written.

    Raises:
        RuntimeError: the run failed, or its process ended without a result.
    """
    from streamselect.core import app_tuning, sports_catalog
    from streamselect.core.app_logging import active_log_file

    context = multiprocessing.get_context("spawn")      # never a copy of the window's Qt state
    here, there = context.Pipe(duplex=False)
    process = context.Process(target=_run, name="games", daemon=True, args=({
        "db_url": str(db.engine.url), "overrides": dict(overrides or {}),
        "tuning": app_tuning.in_use(), "own_leagues": sports_catalog.own_in_use(),
        "log_file": active_log_file()}, there))
    process.start()
    there.close()                   # the child holds its own copy
    started(process)
    try:
        counts, reason = here.recv()
    except EOFError:
        counts, reason = None, "its process ended early"
    finally:
        here.close()
        process.join(5)
    if counts is None:
        raise RuntimeError(reason)
    return counts
