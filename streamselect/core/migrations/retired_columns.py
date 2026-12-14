"""Empty the columns a field left behind when it moved to one home.

Each of a channel's facts is being given ONE place it is stored (owner,
2026-12-02: "single sources of truth"). When a duplicate copy is retired, the
code stops writing and reading it at once; this task empties the values an
existing library still holds, so no stale copy survives to be read by mistake.

The columns are EMPTIED, not dropped: an older build still names them (the
original schema had ``channels.quality``), and SQLite would refuse to start
that build without them. A fresh database never has them, so nothing runs.

Add a retired column to :data:`RETIRED` and bump :data:`CURRENT_VERSION`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from loguru import logger
from sqlalchemy import text

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

#: (table, column) pairs no code reads or writes any more.
#: 1: quality — the substring-guess ``quality`` column and the never-read
#:    ``source_quality_flags`` (detected_quality is quality's one home).
#: 2: the title-details copies of rating and TMDb id (the channel's
#:    detected_rating / detected_tmdb_id are their one home) and the provider's
#:    is_adult flag (folded into detected_restricted, the one "restricted" value).
#: 3: genre_enrich_state, the fetch-once marker of the eager genre backfill
#:    (removed 2026-12-13); nothing reads it.
RETIRED: tuple[tuple[str, str], ...] = (
    ("channels", "quality"),
    ("channels", "source_quality_flags"),
    ("metadata", "rating"),
    ("metadata", "tmdb_id"),
    ("channels", "is_adult"),
    ("channels", "genre_enrich_state"),
)
CURRENT_VERSION: int = 3

#: Run before emptying, each only when the column it reads still exists: carry
#: what only the retired copy knew into the one home.
CARRY: tuple[tuple[str, str, str], ...] = (
    ("metadata", "rating",
     "UPDATE channels SET detected_rating = (SELECT m.rating FROM metadata m "
     "WHERE m.id = channels.metadata_id AND m.rating > 0) "
     "WHERE detected_rating IS NULL AND metadata_id IN (SELECT id FROM metadata WHERE rating > 0)"),
    ("metadata", "tmdb_id",
     "UPDATE channels SET detected_tmdb_id = (SELECT m.tmdb_id FROM metadata m "
     "WHERE m.id = channels.metadata_id AND m.tmdb_id <> '') "
     "WHERE (detected_tmdb_id IS NULL OR detected_tmdb_id = '') "
     "AND metadata_id IN (SELECT id FROM metadata WHERE tmdb_id <> '')"),
    ("channels", "is_adult",
     "UPDATE channels SET detected_restricted = 1 WHERE is_adult = 1"),
)


class RetiredColumnsTask:
    """Null every value left in a retired column."""

    id: str = "retired_columns"
    label: str = "Tidying retired fields"

    def __init__(self, db: "Database") -> None:
        self._db = db

    def _present(self) -> list[tuple[str, str]]:
        found = []
        with self._db.engine.connect() as conn:
            for table, column in RETIRED:
                cols = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
                if column in cols:
                    found.append((table, column))
        return found

    def needs_run(self, config: "Config") -> bool:
        """True until this version has run over a library that has a retired column."""
        if (config.retired_columns_version or 0) >= CURRENT_VERSION:
            return False
        try:
            return bool(self._present())
        except Exception:
            logger.exception("retired_columns: could not check; skipping")
            return False

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool], config: "Config | None" = None) -> None:
        """Empty each retired column present, one statement per column."""
        present = self._present()
        for table, column, sql in CARRY:
            if (table, column) in present and not is_cancelled():
                with self._db.engine.begin() as conn:
                    n = conn.execute(text(sql)).rowcount or 0
                logger.info("retired_columns: carried {:,} value(s) out of {}.{}", n, table, column)
        progress_cb(0, len(present))
        for i, (table, column) in enumerate(present, 1):
            if is_cancelled():
                return
            with self._db.engine.begin() as conn:
                n = conn.execute(text(
                    f"UPDATE {table} SET {column} = NULL WHERE {column} IS NOT NULL")).rowcount or 0
            logger.info("retired_columns: {}.{} emptied on {:,} row(s)", table, column, n)
            progress_cb(i, len(present))

    def on_completed(self, config: "Config") -> None:
        """Stamp the version so this stops checking on every launch."""
        config.retired_columns_version = CURRENT_VERSION
        config.save()
