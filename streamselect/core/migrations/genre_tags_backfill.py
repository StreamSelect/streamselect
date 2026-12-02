"""Backfill: the genre tags become complete and ordered, the one home of genre.

Genre had four homes (two name-derived columns, ``metadata.genres`` and the
tags), and screens disagreed by reading different ones. The tags are the one
home now; new metadata saves write their genres there
(``tag_decomposer.metadata_genre_tags``). This sweep converts what is already
stored: on the owner's library 3,498 channels had metadata genres and no genre
tag at all, and many more had only some of theirs ("Star Trek: First Contact"
tagged Science Fiction, without its Action and Adventure).

Passes, while the old columns still exist:

1. **Order.** A genre link records its position (``ord``) so the first genre is
   the one the source led with. New tags get it at ingestion; existing links
   take it from ``detected_genres``, which holds exactly that order today.
2. **Complete.** Any genre in ``detected_genres`` with no tag on that channel
   becomes one (measured: 1 of 499k channels), so the tags hold everything the
   columns did before they go.
3. **Retire.** ``detected_genre`` / ``detected_genres`` and their index are
   dropped (4.3 s on a 499k-channel library). Nothing reads them any more.

Then **metadata genres** become tags, by keyset reads on ``channel_key`` and
one bulk upsert per batch, like ``credit_tags_backfill``. The links carry the
persistent ``metadata`` feeder, so a later re-tag keeps them. Then the
``metadata.genres`` column is emptied: nothing reads it any more. It is emptied
rather than dropped because an older build still selects it and would fail to
start without it (the two channel columns are safe to drop: an older build
re-adds them itself).
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Callable

from loguru import logger
from sqlalchemy import text

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

#: Bumped when this should sweep again. 2: metadata.genres is emptied after
#: its genres became tags (version 1 converted them and kept the column).
CURRENT_VERSION: int = 2

_BATCH = 2000

_HAS_GENRES = "(m.genres IS NOT NULL AND m.genres NOT IN ('', '[]', 'null'))"


def _loads(value) -> list:
    if not value:
        return []
    try:
        loaded = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        return []
    return loaded if isinstance(loaded, list) else []


_ORDER_SPAN = 20000

#: Position of each unordered genre link in its channel's detected_genres.
_SET_ORDER = (
    "UPDATE content_tags SET ord = ("
    " SELECT CAST(je.key AS INTEGER) FROM channels c, json_each(c.detected_genres) je"
    " WHERE c.channel_key = content_tags.channel_key"
    "   AND je.value = (SELECT t.value FROM tags t WHERE t.id = content_tags.tag_id)"
    " ORDER BY je.key LIMIT 1) "
    "WHERE ord IS NULL AND channel_key > :lo AND channel_key <= :hi "
    "  AND tag_id IN (SELECT id FROM tags WHERE type = 'genre')"
)


class GenreTagsBackfillTask:
    """Order the genre links, then convert stored metadata genres into tags."""

    id: str = "genre_tags_backfill"
    label: str = "Indexing genres"

    def __init__(self, db: "Database") -> None:
        self._db = db

    def _has_metadata_genres_column(self) -> bool:
        """Whether ``metadata.genres`` exists (a fresh database never has it)."""
        with self._db.engine.connect() as conn:
            return any(row[1] == "genres" for row in conn.execute(text("PRAGMA table_info(metadata)")))

    def _old_columns(self) -> set[str]:
        """Which of the retired channel genre columns this database still has."""
        with self._db.engine.connect() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(channels)"))}
        return cols & {"detected_genre", "detected_genres"}

    def needs_run(self, config: "Config") -> bool:
        """True until this version has run over a library that has genres."""
        if (config.genre_tags_backfill_version or 0) >= CURRENT_VERSION:
            return False
        try:
            if self._old_columns():
                return True
            if not self._has_metadata_genres_column():
                return False
            with self._db.engine.connect() as conn:
                return bool(conn.execute(text(
                    f"SELECT EXISTS(SELECT 1 FROM metadata m WHERE {_HAS_GENRES})")).scalar())
        except Exception:
            logger.exception("genre_tags_backfill: could not check; skipping")
            return False

    def _order_links(self, is_cancelled: Callable[[], bool]) -> None:
        """Pass 1: existing genre links take their position from detected_genres."""
        with self._db.engine.connect() as conn:
            top = conn.execute(text("SELECT MAX(channel_key) FROM channels")).scalar() or 0
        lo, ordered = -1, 0
        while lo < top and not is_cancelled():
            hi = lo + _ORDER_SPAN
            with self._db.engine.begin() as conn:
                ordered += conn.execute(text(_SET_ORDER), {"lo": lo, "hi": hi}).rowcount or 0
            lo = hi
        logger.info("genre_tags_backfill: {:,} genre link(s) ordered", ordered)

    def _complete_from_columns(self) -> None:
        """Pass 2: a genre the old columns hold and the tags lack becomes a tag."""
        from streamselect.core.repositories.tag import TagRepository
        with self._db.engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT c.id, je.value, CAST(je.key AS INTEGER) "
                "FROM channels c, json_each(c.detected_genres) je "
                "WHERE c.detected_genres IS NOT NULL AND c.detected_genres NOT IN ('', '[]', 'null') "
                "  AND NOT EXISTS (SELECT 1 FROM content_tags ct JOIN tags t ON t.id = ct.tag_id "
                "    WHERE ct.channel_key = c.channel_key AND t.type = 'genre' AND t.value = je.value)"
            )).all()
        mapping: dict[str, list] = {}
        for cid, value, pos in rows:
            if value:
                mapping.setdefault(cid, []).append(("genre", value, "genre", None, pos))
        if mapping:
            with self._db.session_scope() as session:
                TagRepository(session).set_content_tags_bulk(mapping)
        logger.info("genre_tags_backfill: {:,} genre(s) only the old columns had", len(rows))

    def _drop_old_columns(self) -> None:
        """Pass 3: the old columns go; the index first, or SQLite refuses."""
        with self._db.engine.begin() as conn:
            conn.execute(text("DROP INDEX IF EXISTS ix_channels_detected_genre"))
            for col in sorted(self._old_columns()):
                conn.execute(text(f"ALTER TABLE channels DROP COLUMN {col}"))
        logger.info("genre_tags_backfill: detected_genre / detected_genres dropped")

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool], config: "Config | None" = None) -> None:
        """Order and complete the genre tags, retire the old columns, then
        convert stored metadata genres."""
        if self._old_columns():
            self._order_links(is_cancelled)
            if is_cancelled():
                return
            self._complete_from_columns()
            self._drop_old_columns()
        if self._has_metadata_genres_column():
            self._tag_metadata_genres(progress_cb, is_cancelled)
            if not is_cancelled():
                self._empty_metadata_genres()

    def _empty_metadata_genres(self) -> None:
        """The metadata genres are tags now; the column keeps nothing."""
        with self._db.engine.begin() as conn:
            emptied = conn.execute(text(
                "UPDATE metadata SET genres = NULL WHERE genres IS NOT NULL")).rowcount or 0
        logger.info("genre_tags_backfill: metadata.genres emptied on {:,} row(s)", emptied)

    def _tag_metadata_genres(self, progress_cb: Callable[[int, int], None],
                             is_cancelled: Callable[[], bool]) -> None:
        """Every channel's stored metadata genres become genre tags."""
        from streamselect.core.repositories.tag import TagRepository
        from streamselect.core.tag_decomposer import metadata_genre_tags

        with self._db.engine.connect() as conn:
            total = conn.execute(text(
                "SELECT COUNT(*) FROM channels c JOIN metadata m "
                f"ON m.id = c.metadata_id WHERE {_HAS_GENRES}")).scalar() or 0
        done, last_key, written = 0, -1, 0
        progress_cb(0, total)
        while not is_cancelled():
            with self._db.engine.connect() as conn:
                rows = conn.execute(text(
                    "SELECT c.channel_key, c.id, m.genres "
                    "FROM channels c JOIN metadata m ON m.id = c.metadata_id "
                    f"WHERE c.channel_key > :k AND {_HAS_GENRES} "
                    "ORDER BY c.channel_key LIMIT :n"), {"k": last_key, "n": _BATCH}).all()
            if not rows:
                break
            mapping = {}
            for key, cid, genres in rows:
                items = metadata_genre_tags(_loads(genres))
                if items:
                    mapping[cid] = items
                last_key = key
            if mapping:
                with self._db.session_scope() as session:
                    TagRepository(session).set_content_tags_bulk(mapping)
                written += sum(len(v) for v in mapping.values())
            done += len(rows)
            progress_cb(done, total)
        logger.info("genre_tags_backfill: {:,} channel(s), {:,} genre link(s)",
                    done, written)

    def on_completed(self, config: "Config") -> None:
        """Stamp the version so this stops checking on every launch."""
        config.genre_tags_backfill_version = CURRENT_VERSION
        config.save()
