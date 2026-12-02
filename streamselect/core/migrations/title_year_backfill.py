"""Backfill: every title's ONE year, and decade tags made from it.

A title's year was worked out twice: ``detected_year`` (the name's year, else
the metadata year) and ``detected_release_year`` (the provider's release date,
else the FIRST 4-digit run in the name). Discover's year and decade shelves read
the second, Browse/recipes' decade filter read decade tags made from the first,
and the two disagreed on 487 titles of a 499k-channel library, 367 by more than
a year — mostly a number in the title ("1962 Halloween Massacre (2023)" filed
under 1962).

``detected_release_year`` is now the one year (``content_identity.title_year``:
release date, then metadata year, then the name reader's year), and decade tags
are made from it. This recomputes both for an existing library from stored
columns only (no name is re-parsed): ``detected_year`` already holds the name
reader's year, else the metadata year, so it stands in for both fallbacks.

Keyset batches on ``channel_key``; decade links are rewritten only for channels
whose decade changed.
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

_BATCH = 5000

_ROWS = (
    "SELECT c.channel_key, c.id, c.name, c.detected_release_year, c.detected_year, m.year, "
    "  json_extract(c.raw_data, '$.releaseDate'), json_extract(c.raw_data, '$.release_date'), "
    "  (SELECT t.value FROM content_tags ct JOIN tags t ON t.id = ct.tag_id "
    "     WHERE ct.channel_key = c.channel_key AND t.type = 'decade' AND ct.source = 0 LIMIT 1) "
    "FROM channels c LEFT JOIN metadata m ON m.id = c.metadata_id "
    "WHERE c.channel_key > :k ORDER BY c.channel_key LIMIT :n"
)


def _decade(year: int | None) -> str | None:
    from streamselect.core.tag_decomposer import _year_to_decade
    found = _year_to_decade(str(year)) if year else None
    return found[1] if found else None


class TitleYearBackfillTask:
    """Recompute each title's one year and rebuild its decade tag from it."""

    id: str = "title_year_backfill"
    label: str = "Settling each title's year"

    def __init__(self, db: "Database") -> None:
        self._db = db

    def needs_run(self, config: "Config") -> bool:
        """True until this version has run over a library that has channels."""
        if (config.title_year_backfill_version or 0) >= CURRENT_VERSION:
            return False
        try:
            with self._db.engine.connect() as conn:
                return bool(conn.execute(text("SELECT EXISTS(SELECT 1 FROM channels)")).scalar())
        except Exception:
            logger.exception("title_year_backfill: could not check; skipping")
            return False

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool], config: "Config | None" = None) -> None:
        """Every channel's year, then its decade tag where that changed."""
        from streamselect.core.content_identity import title_year
        from streamselect.core.repositories.tag import TagRepository

        with self._db.engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM channels")).scalar() or 0
        done, last_key, years_changed, decades_changed = 0, -1, 0, 0
        progress_cb(0, total)
        while not is_cancelled():
            with self._db.engine.connect() as conn:
                rows = conn.execute(text(_ROWS), {"k": last_key, "n": _BATCH}).all()
            if not rows:
                break
            new_years: list[dict] = []
            redo: dict[str, list] = {}
            for key, cid, name, stored, name_year, meta_year, rd1, rd2, old_decade in rows:
                last_key = key
                year = title_year({"releaseDate": rd1, "release_date": rd2},
                                  metadata_year=meta_year, name_year=name_year, name=name)
                if year != stored:
                    new_years.append({"k": key, "y": year})
                decade = _decade(year)
                if decade != old_decade:
                    redo[cid] = [("decade", decade, "name_parse")] if decade else []
            with self._db.session_scope() as session:
                if new_years:
                    session.execute(text(
                        "UPDATE channels SET detected_release_year = :y WHERE channel_key = :k"), new_years)
                if redo:
                    session.execute(text(
                        "DELETE FROM content_tags WHERE source = 0 AND channel_key IN "
                        "(SELECT channel_key FROM channels WHERE id IN (SELECT value FROM json_each(:ids))) "
                        "AND tag_id IN (SELECT id FROM tags WHERE type = 'decade')"),
                        {"ids": json.dumps(list(redo))})
                    TagRepository(session).set_content_tags_bulk({c: v for c, v in redo.items() if v})
            years_changed += len(new_years)
            decades_changed += len(redo)
            done += len(rows)
            progress_cb(done, total)
        logger.info("title_year_backfill: {:,} channel(s), {:,} year(s) and {:,} decade(s) changed",
                    done, years_changed, decades_changed)

    def on_completed(self, config: "Config") -> None:
        """Stamp the version so this stops checking on every launch."""
        config.title_year_backfill_version = CURRENT_VERSION
        config.save()
