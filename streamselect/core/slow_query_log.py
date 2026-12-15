"""Log every database query slow enough to explain a wait, with who asked for it.

The freeze log can show what the main thread was doing, but not what held the
background pools: when the first channel list came late, nothing said which
queries were running (roadmap, 2026-12-09). This writes one line per slow query,
naming its thread, its duration, the app code that issued it and the start of
the SQL, so the next slow launch answers that question from the log alone.

The threshold defaults to 500 ms and can be changed without a rebuild through
``STREAMSELECT_SLOW_QUERY_MS``, the same way ``STREAMSELECT_LOG_LEVEL`` works.
"""

from __future__ import annotations

import os
import threading
import time
import traceback

from loguru import logger

DEFAULT_SLOW_QUERY_MS = 500
_SQL_CHARS = 160


def threshold_ms() -> float:
    """The slow-query threshold in milliseconds, from the environment or the default."""
    try:
        return float(os.environ.get("STREAMSELECT_SLOW_QUERY_MS", DEFAULT_SLOW_QUERY_MS))
    except ValueError:
        return float(DEFAULT_SLOW_QUERY_MS)


def _caller() -> str:
    """The innermost app frame outside the database layer: who asked."""
    for frame in reversed(traceback.extract_stack()[:-3]):
        name = frame.filename.replace("\\", "/")
        if "/streamselect/" in name and "/site-packages/" not in name \
                and not name.endswith(("slow_query_log.py", "core/database.py")):
            return f"{name.rsplit('/streamselect/', 1)[-1]}:{frame.lineno} in {frame.name}"
    return "?"


def install(engine, event) -> None:
    """Time every statement *engine* runs and log the slow ones.

    *event* is ``sqlalchemy.event``, handed in by the database module: only the
    data layer imports SQLAlchemy (tests/test_data_layer_boundary.py).
    """
    limit = threshold_ms()

    def _start(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("_query_started", []).append(time.perf_counter())

    def _end(conn, cursor, statement, parameters, context, executemany):
        started = conn.info.get("_query_started")
        if not started:
            return
        ms = (time.perf_counter() - started.pop()) * 1000
        if ms >= limit:
            sql = " ".join(statement.split())[:_SQL_CHARS]
            logger.info("slow query {:.0f}ms on {} from {}: {}",
                        ms, threading.current_thread().name, _caller(), sql)

    event.listen(engine, "before_cursor_execute", _start)
    event.listen(engine, "after_cursor_execute", _end)
