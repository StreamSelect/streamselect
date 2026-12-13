"""Backfill: every title's years (first, last) and decade tags made from them.

A title's year was worked out twice: ``detected_year`` (the name's year, else
the metadata year) and ``detected_release_year`` (the provider's release date,
else the FIRST 4-digit run in the name). Discover's year and decade shelves read
the second, Browse/recipes' decade filter read decade tags made from the first,
and the two disagreed on 487 titles of a 499k-channel library, 367 by more than
a year — mostly a number in the title ("1962 Halloween Massacre (2023)" filed
under 1962).

Now a title has a FIRST year (``detected_release_year``, by
``content_identity.title_year``) and a LAST year (``detected_last_year``, from a
range in its name, or its episodes' air dates once the series is opened — see
``core/title_years.py``), and one decade tag per decade its span touches. This
recomputes them for an existing library from stored columns only (no name is
re-parsed): ``detected_year`` already holds the name reader's year, else the
metadata year, so it stands in for both fallbacks. Then a range one copy of a
title knows is shared with its other copies.

Keyset batches on ``channel_key``; decade links are rewritten only for channels
whose decades changed.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Callable

from loguru import logger
from sqlalchemy import text

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

#: Bumped when this should sweep again. 2: first AND last year, a decade tag
#: per decade spanned, ranges shared among copies. 3: no year for live channels,
#: and a bare future number in a name is not a year ("2036 Origin Unknown").
CURRENT_VERSION: int = 3

_BATCH = 5000

_ROWS = (
    "SELECT c.channel_key, c.id, c.name, c.media_type, c.detected_release_year, c.detected_last_year, "
    "  c.detected_still_running, c.detected_year, m.year, "
    "  json_extract(c.raw_data, '$.releaseDate'), json_extract(c.raw_data, '$.release_date'), "
    "  (SELECT group_concat(t.type || ':' || t.value) FROM content_tags ct JOIN tags t ON t.id = ct.tag_id "
    "     WHERE ct.channel_key = c.channel_key AND t.type IN ('decade', 'year') AND ct.source = 0) "
    "FROM channels c LEFT JOIN metadata m ON m.id = c.metadata_id "
    "WHERE c.channel_key > :k ORDER BY c.channel_key LIMIT :n"
)


class TitleYearBackfillTask:
    """Recompute each title's first and last year and rebuild its decade tags."""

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
        """Every channel's years, ranges shared among copies, then decade tags."""
        from streamselect.core.repositories.tag import TagRepository
        from streamselect.core.title_years import ingest_years, year_tags
        from streamselect.data.title_years import share_ranges_among_copies

        with self._db.engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM channels")).scalar() or 0
        progress_cb(0, total)
        changed = self._sweep(lambda rows: self._years(rows, ingest_years), is_cancelled,
                              lambda n: progress_cb(min(n, total), total * 2))
        if is_cancelled():
            return
        with self._db.session_scope() as session:
            shared = share_ranges_among_copies(session)
        retagged = self._sweep(lambda rows: self._decades(rows, year_tags, TagRepository), is_cancelled,
                               lambda n: progress_cb(min(total + n, total * 2), total * 2))
        logger.info("title_year_backfill: {:,} channel(s); {:,} year(s) changed, {:,} shared "
                    "from copies, {:,} decade set(s) rewritten", total, changed, shared, retagged)

    def _sweep(self, handle, is_cancelled, progress) -> int:
        """Keyset batches over every channel; *handle* returns how many it changed."""
        done, last_key, changed = 0, -1, 0
        while not is_cancelled():
            with self._db.engine.connect() as conn:
                rows = conn.execute(text(_ROWS), {"k": last_key, "n": _BATCH}).all()
            if not rows:
                break
            last_key = rows[-1][0]
            changed += handle(rows)
            done += len(rows)
            progress(done)
        return changed

    def _years(self, rows, ingest_years) -> int:
        updates = []
        for key, _cid, name, media_type, first, last, _running, name_year, meta_year, rd1, rd2, _dec in rows:
            new_first, new_last = ingest_years({"releaseDate": rd1, "release_date": rd2},
                                               metadata_year=meta_year, name_year=name_year,
                                               name=name, known_last=last, media_type=media_type)
            if (new_first, new_last) != (first, last):
                updates.append({"k": key, "f": new_first, "l": new_last})
        if updates:
            with self._db.session_scope() as session:
                session.execute(text("UPDATE channels SET detected_release_year = :f, "
                                     "detected_last_year = :l WHERE channel_key = :k"), updates)
        return len(updates)

    def _decades(self, rows, year_tags, TagRepository) -> int:
        redo: dict[str, list] = {}
        for _key, cid, _name, _media_type, first, last, running, *_rest, old in rows:
            want = year_tags(first, last, bool(running))
            if {f"{t}:{v}" for t, v in want} != set((old or "").split(",")) - {""}:
                redo[cid] = [(t, v, "name_parse") for t, v in want]
        if redo:
            with self._db.session_scope() as session:
                session.execute(text(
                    "DELETE FROM content_tags WHERE source = 0 AND channel_key IN "
                    "(SELECT channel_key FROM channels WHERE id IN (SELECT value FROM json_each(:ids))) "
                    "AND tag_id IN (SELECT id FROM tags WHERE type IN ('decade', 'year'))"),
                    {"ids": json.dumps(list(redo))})
                TagRepository(session).set_content_tags_bulk({c: v for c, v in redo.items() if v})
        return len(redo)

    def on_completed(self, config: "Config") -> None:
        """Stamp the version so this stops checking on every launch."""
        config.title_year_backfill_version = CURRENT_VERSION
        config.save()
