"""Backfill: every title's metadata genres as genre tags.

Genre had four homes (two name-derived columns, ``metadata.genres`` and the
tags), and screens disagreed by reading different ones. The tags are the one
home now; new metadata saves write their genres there
(``tag_decomposer.metadata_genre_tags``). This sweep converts what is already
stored: on the owner's library 3,498 channels had metadata genres and no genre
tag at all, and many more had only some of theirs ("Star Trek: First Contact"
tagged Science Fiction, without its Action and Adventure).

Keyset reads on ``channel_key`` and one bulk upsert per batch, like
``credit_tags_backfill``. The links carry the persistent ``metadata`` feeder,
so a later re-tag keeps them.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Callable

from loguru import logger
from sqlalchemy import text

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

#: Bumped when this should sweep again.
CURRENT_VERSION: int = 1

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


class MetadataGenreTagsBackfillTask:
    """Convert stored metadata genres into genre tags."""

    id: str = "metadata_genre_tags_backfill"
    label: str = "Indexing genres"

    def __init__(self, db: "Database") -> None:
        self._db = db

    def needs_run(self, config: "Config") -> bool:
        """True until this version has run over a library with metadata genres."""
        if getattr(config, "metadata_genre_tags_backfill_version", 0) >= CURRENT_VERSION:
            return False
        try:
            with self._db.engine.connect() as conn:
                return bool(conn.execute(text(
                    "SELECT EXISTS(SELECT 1 FROM channels c JOIN metadata m "
                    f"ON m.id = c.metadata_id WHERE {_HAS_GENRES})")).scalar())
        except Exception:
            logger.exception("metadata_genre_tags_backfill: could not check; skipping")
            return False

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool], config: "Config | None" = None) -> None:
        """Convert every channel's stored metadata genres, batch by batch."""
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
        logger.info("metadata_genre_tags_backfill: {:,} channel(s), {:,} genre link(s)",
                    done, written)

    def on_completed(self, config: "Config") -> None:
        """Stamp the version so this stops checking on every launch."""
        config.metadata_genre_tags_backfill_version = CURRENT_VERSION
        config.save()
