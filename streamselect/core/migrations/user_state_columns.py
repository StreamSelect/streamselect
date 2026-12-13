"""Move an older library's user state off ``channels``/``episodes``, then drop the columns.

The user's own state (favorite, hidden, history, progress, own categories) has one
home: ``user_channel_state`` / ``user_episode_state`` (:mod:`streamselect.core.user_state`).
Older libraries still carry it as columns on the catalog rows. Two steps:

1. :func:`carry_user_state_columns`, at startup before anything reads the state:
   copy every row that carries state into the state tables (the columns win: they
   are what the last version read), check that every one arrived with equal
   values, and remove the triggers that mirrored the columns. One transaction; a
   failed check rolls it all back and is retried next launch. Once done, the
   ``user_state_carried`` marker table says so, and the columns are never read
   again: from then on the state tables move on and the columns go stale.
2. :class:`UserStateColumnsDropTask`, in the background: drop those columns (and
   the retired copies :mod:`.retired_columns` already emptied), with the indexes
   and triggers that name them. After this an older version cannot open the
   library (owner, 2026-12-10: "better to cut it clean").

A fresh library has neither the columns nor the triggers, so nothing runs.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING, Callable

from loguru import logger

from streamselect.core.user_state import _MIRRORS, CHANNEL_FIELDS, NOT_NULL_FIELDS, default_of

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

MARKER = "user_state_carried"

#: Retired copies emptied by RetiredColumnsTask, dropped here once it has run.
RETIRED_DROPS: tuple[tuple[str, str], ...] = (
    ("channels", "quality"),
    ("channels", "source_quality_flags"),
    ("channels", "is_adult"),
    ("metadata", "rating"),
    ("metadata", "tmdb_id"),
)

# History:
#   1 — drop the user-state columns and the retired copies (2026-12-11).
CURRENT_VERSION: int = 1


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}


def _has_table(conn, name: str) -> bool:
    return conn.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).first() is not None


def _state_columns_present(conn) -> dict[str, list[str]]:
    """``{source table: [user-state columns it still has]}``."""
    found = {}
    for _table, _key, source, _snap, fields in _MIRRORS:
        cols = _columns(conn, source)
        present = [f for f, _ in fields if f in cols]
        if present:
            found[source] = present
    return found


def _value(field: str, present: list[str]) -> str:
    if field not in present:
        default = default_of(field)
        return "NULL" if default is None else str(int(default))
    return f"COALESCE(s.{field}, 0)" if field in NOT_NULL_FIELDS else f"s.{field}"


def _carry_sql(state: str, key: str, source: str, snapshot: dict, fields, present):
    """(upsert, count of rows that did not arrive) for one source table."""
    names = [f for f, _ in fields]
    has_state = " OR ".join(test.replace("NEW.", "s.") for f, test in fields if f in present)
    cols = [key, *snapshot, *names]
    values = ["s.id", *(e.format(r="s") for e in snapshot.values()),
              *(_value(f, present) for f in names)]
    # Only the columns the source still has: a field it never had (a like) may already
    # hold state that a NULL from here would wipe.
    updates = ", ".join(f"{f} = excluded.{f}" for f in names if f in present)
    upsert = (f"INSERT INTO {state} ({', '.join(cols)}) SELECT {', '.join(values)} "
              f"FROM {source} s WHERE {has_state} "
              f"ON CONFLICT({key}) DO UPDATE SET {updates}, updated_at = CURRENT_TIMESTAMP")
    differs = " OR ".join(f"u.{f} IS NOT {_value(f, present)}" for f in names if f in present)
    missing = (f"SELECT COUNT(*) FROM {source} s LEFT JOIN {state} u ON u.{key} = s.id "
               f"WHERE ({has_state}) AND (u.{key} IS NULL OR {differs})")
    return upsert, missing


def carry_user_state_columns(engine) -> None:
    """Step 1 (see the module docstring), then the likes. Cheap when there is nothing to do."""
    _carry_columns(engine)
    carry_user_ratings(engine)


RATINGS_MARKER = "user_ratings_carried"


def carry_user_ratings(engine) -> None:
    """Copy ``user_ratings`` (like/dislike) into ``user_channel_state``, once.

    The old table is kept as it was, never dropped: an older build still reads it.
    A rating whose channel is gone has no identity to record and stays behind.
    """
    with engine.connect() as conn:
        if not _has_table(conn, "user_ratings") or _has_table(conn, RATINGS_MARKER):
            return
    try:
        with engine.begin() as conn:
            zeros = [f for f, _ in CHANNEL_FIELDS if f in NOT_NULL_FIELDS]
            copied = conn.exec_driver_sql(
                "INSERT INTO user_channel_state (channel_id, provider_id, source_id, title, "
                f"media_type, content_key, user_rating, rated_at, {', '.join(zeros)}) "
                "SELECT c.id, c.provider_id, COALESCE(c.source_id, ''), COALESCE(c.name, ''), "
                f"c.media_type, c.content_key, r.rating, r.rated_at, {', '.join('0' * len(zeros))} "
                "FROM user_ratings r JOIN channels c ON c.id = r.channel_id WHERE true "
                "ON CONFLICT(channel_id) DO UPDATE SET user_rating = excluded.user_rating, "
                "rated_at = excluded.rated_at, updated_at = CURRENT_TIMESTAMP").rowcount or 0
            conn.exec_driver_sql(f"CREATE TABLE {RATINGS_MARKER} "
                                 "(at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    except Exception:
        logger.exception("user state: carrying likes failed; will retry next launch")
        return
    logger.info("user state: carried {:,} like(s)/dislike(s)", copied)


def _carry_columns(engine) -> None:
    with engine.connect() as conn:
        present = _state_columns_present(conn)
        carried = _has_table(conn, MARKER)
    if not present or carried:
        return
    started = time.monotonic()
    try:
        with engine.begin() as conn:
            # The copies first: pysqlite opens the transaction at the first data
            # write, and DDL issued before it would commit on its own.
            for state, key, source, snapshot, fields in _MIRRORS:
                if source not in present:
                    continue
                upsert, missing = _carry_sql(state, key, source, snapshot, fields,
                                             present[source])
                copied = conn.exec_driver_sql(upsert).rowcount or 0
                left = conn.exec_driver_sql(missing).scalar() or 0
                if left:
                    raise RuntimeError(f"{left} row(s) of {source} did not arrive in {state}")
                logger.info("user state: carried {:,} {} row(s) into {}", copied, source, state)
            for state, *_rest in _MIRRORS:
                for when in ("insert", "update"):
                    conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS {state}_on_{when}")
            conn.exec_driver_sql(f"CREATE TABLE {MARKER} (at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
            conn.exec_driver_sql(f"INSERT INTO {MARKER} DEFAULT VALUES")
    except Exception:
        # Everything rolled back: the columns still hold the state and the next
        # launch tries again. Until then the app reads what the tables had.
        logger.exception("user state: carrying the old columns failed; kept them, will retry")
        return
    logger.info("user state: old columns carried in {:.1f} s", time.monotonic() - started)


def _drops(conn, retired_done: bool) -> list[tuple[str, str]]:
    drops = [(table, col) for table, cols in _state_columns_present(conn).items() for col in cols]
    if retired_done:
        for table, col in RETIRED_DROPS:
            if col in _columns(conn, table):
                drops.append((table, col))
    return drops


def _named_in(conn, kind: str, table: str, column: str) -> list[str]:
    """Indexes or triggers on *table* whose SQL names *column*."""
    word = re.compile(rf"\b{re.escape(column)}\b", re.IGNORECASE)
    rows = conn.exec_driver_sql(
        "SELECT name, sql FROM sqlite_master WHERE type = ? AND tbl_name = ? AND sql IS NOT NULL",
        (kind, table)).all()
    return [name for name, sql in rows if word.search(sql)]


class UserStateColumnsDropTask:
    """Drop the carried user-state columns and the emptied retired ones."""

    id: str = "user_state_columns"
    label: str = "Removing old copies of your favorites and history"

    def __init__(self, db: "Database") -> None:
        self._db = db
        self._retired_done = False

    def needs_run(self, config: "Config") -> bool:
        """True while a carried library still has a column to drop."""
        from streamselect.core.migrations.retired_columns import CURRENT_VERSION as RETIRED

        self._retired_done = (config.retired_columns_version or 0) >= RETIRED
        with self._db.engine.connect() as conn:
            return _has_table(conn, MARKER) and bool(_drops(conn, self._retired_done))

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool]) -> None:
        """One column per transaction (SQLite rewrites the table for each), so a
        cancel between them leaves a library that works and finishes next time."""
        with self._db.engine.connect() as conn:
            drops = _drops(conn, self._retired_done)
        for i, (table, column) in enumerate(drops):
            if is_cancelled():
                return
            progress_cb(i, len(drops))
            started = time.monotonic()
            with self._db.engine.begin() as conn:
                for kind in ("trigger", "index"):
                    for name in _named_in(conn, kind, table, column):
                        conn.exec_driver_sql(f"DROP {kind.upper()} IF EXISTS {name}")
                conn.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN {column}")
            logger.info("user_state_columns: dropped {}.{} ({:.1f} s)",
                        table, column, time.monotonic() - started)
        progress_cb(len(drops), len(drops))

    def on_completed(self, config: "Config") -> None:
        """Stamp the version (the columns themselves are the real record)."""
        config.user_state_columns_version = CURRENT_VERSION
        config.save()
