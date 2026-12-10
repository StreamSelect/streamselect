"""Migration task: collection tags become the collection each row shows.

Background
----------
A collection lived in two places that disagreed: ``channels.detected_collection``
(the cleaned category the row's chip shows: "AMAZON PRIME", "NETFLIX MOVIE") and
the collection tags Browse and the filters read, built from whatever words the
category left over once language, quality and platform were taken out ("Ar-Sub",
"Movies"). On one 499k-channel library they differed on 102,210 channels, 91,802
had a chip and no tag, and 18,761 had a tag and no chip, almost all generic words
("Series", "Film", "4K Movies"). Owner, 2026-12-09: the row's wording is the one
home. Ingestion now builds the tag from ``detected_collection``
(``tag_backfill._collect_tags``); this task rebuilds the existing tags to match.

What it does
------------
1. Carries the user's collection exclusions (``global_filter_excluded_collections``,
   ``[provider_id, value]`` pairs keyed on the OLD tag wording) over to the
   collections the excluded channels show, so nothing hidden comes back.
2. In plain SQL (seconds, not a re-tag of every channel): drops the generated
   collection links, deletes collection tags nothing else links to, creates one
   tag per collection (the most common spelling of each, case-folded), and links
   every channel to its row's collection. User-made links are never touched.

Idempotency
-----------
Version-gated on ``config.collection_tags_version``. Each statement group runs in
one transaction, so an interrupted run is repeated whole on the next launch.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from loguru import logger
from sqlalchemy import text

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

# History:
#   1 — collection tags rebuilt from channels.detected_collection (2026-12-09).
CURRENT_VERSION: int = 1

_NEW_VALUES_FOR_EXCLUSION = text(
    "SELECT DISTINCT c.detected_collection FROM channels c "
    "JOIN content_tags ct ON ct.channel_key = c.channel_key "
    "JOIN tags t ON t.id = ct.tag_id "
    "WHERE t.type = 'collection' AND t.value = :value AND c.provider_id = :pid "
    "AND c.detected_collection IS NOT NULL AND c.detected_collection <> ''")

_REBUILD = (
    # Generated links only (source 0); a user's own link stays.
    "DELETE FROM content_tags WHERE source = 0 "
    "AND tag_id IN (SELECT id FROM tags WHERE type = 'collection')",
    "DELETE FROM tag_aliases WHERE type = 'collection' AND tag_id IN ("
    "SELECT id FROM tags WHERE type = 'collection' "
    "AND NOT EXISTS (SELECT 1 FROM content_tags ct WHERE ct.tag_id = tags.id))",
    "DELETE FROM tags WHERE type = 'collection' "
    "AND NOT EXISTS (SELECT 1 FROM content_tags ct WHERE ct.tag_id = tags.id)",
    # One tag per case-folded collection: its most common spelling, unless a
    # surviving (user-linked) tag already spells it.
    "INSERT OR IGNORE INTO tags (type, value) "
    "SELECT 'collection', value FROM ("
    "  SELECT detected_collection AS value, lower(detected_collection) AS k, "
    "         ROW_NUMBER() OVER (PARTITION BY lower(detected_collection) "
    "                            ORDER BY COUNT(*) DESC, detected_collection) AS rn "
    "  FROM channels WHERE detected_collection IS NOT NULL AND detected_collection <> '' "
    "  GROUP BY detected_collection) "
    "WHERE rn = 1 AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.type = 'collection' "
    "                             AND lower(t.value) = k)",
    # Each distinct spelling to its tag once (~1.6k rows), then an exact join on
    # the indexed column: lower() on both sides of a 480k-row join took 5 minutes.
    "DROP TABLE IF EXISTS temp._collection_tag",
    "CREATE TEMP TABLE _collection_tag AS "
    "SELECT s.value AS value, (SELECT t.id FROM tags t WHERE t.type = 'collection' "
    "                          AND lower(t.value) = lower(s.value) LIMIT 1) AS tag_id "
    "FROM (SELECT DISTINCT detected_collection AS value FROM channels "
    "      WHERE detected_collection IS NOT NULL AND detected_collection <> '') s",
    "INSERT OR IGNORE INTO content_tags (channel_key, tag_id, source, feeders) "
    "SELECT c.channel_key, m.tag_id, 0, '1' FROM _collection_tag m "
    "JOIN channels c ON c.detected_collection = m.value "
    "WHERE c.channel_key IS NOT NULL AND m.tag_id IS NOT NULL",
    "DROP TABLE temp._collection_tag",
)


class CollectionTagsFromRowTask:
    """Rebuild the collection tags from the collection each row shows."""

    id: str = "collection_tags_from_row"
    label: str = "Matching collections to what each row shows"

    def __init__(self, db: "Database", *, config: "Config | None" = None) -> None:
        self._db = db
        self._config = config
        self._exclusions: "list | None" = None

    def needs_run(self, config: "Config") -> bool:
        """True until this version has run."""
        return (config.collection_tags_version or 0) < CURRENT_VERSION

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool]) -> None:
        """Carry the exclusions over, then rebuild the tags (see the module docstring)."""
        config = self._config
        excluded = list(config.global_filter_excluded_collections or []) if config else []
        progress_cb(0, 2)
        with self._db.engine.connect() as conn:
            carried: list = []
            for pid, value in excluded:
                rows = conn.execute(_NEW_VALUES_FOR_EXCLUSION, {"pid": pid, "value": value}).all()
                new_values = sorted({r[0] for r in rows}) or [value]
                carried.extend([pid, v] for v in new_values if [pid, v] not in carried)
        self._exclusions = carried
        if is_cancelled():
            return
        progress_cb(1, 2)
        with self._db.engine.begin() as conn:
            counts = [conn.execute(text(sql)).rowcount or 0 for sql in _REBUILD]
            # A carried value names the tag as it is now spelled ("Amazon Prime"
            # and "AMAZON PRIME" are one tag), once.
            spelled = {}
            for pid, value in carried:
                tag = conn.execute(text("SELECT value FROM tags WHERE type = 'collection' "
                                        "AND lower(value) = lower(:v)"), {"v": value}).scalar()
                spelled.setdefault((pid, (tag or value).lower()), [pid, tag or value])
            self._exclusions = list(spelled.values())
        logger.info("collection_tags_from_row: {:,} links dropped, {:,} tags made, "
                    "{:,} links made; {} exclusion(s) carried as {}",
                    counts[0], counts[3], counts[6], len(excluded), len(self._exclusions))
        progress_cb(2, 2)

    def on_completed(self, config: "Config") -> None:
        """Save the carried exclusions and stamp the version."""
        if self._exclusions is not None:
            config.global_filter_excluded_collections = self._exclusions
        config.collection_tags_version = CURRENT_VERSION
        config.save()
