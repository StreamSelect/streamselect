"""Background enrichment's reads and writes: which rows to enrich next, and what
a fetch learned (the store behind ``core/metadata_enrichment_queue.py`` and
``core/tmdb_enrichment_manager.py``).

Reads return plain rows (dicts) and the plain ``Provider`` model; writes take the
background write gate, since every caller is a worker thread. Each method closes
its session before returning, so no caller holds one across a network call.
"""

from __future__ import annotations

from datetime import datetime

from streamselect.core.repositories import RepositoryFactory


class EnrichmentArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def _write(self, fn):
        with self._db.session_scope(background=True) as session:
            return fn(RepositoryFactory(session))

    # ── reads ─────────────────────────────────────────────────────────────
    def metadata_candidates(self, batch_size: int, stale_before: datetime, *,
                            with_total: bool) -> "tuple[list[dict], int | None]":
        """One metadata-enrichment batch from visible sources, plus the whole
        work set's size when *with_total*."""
        def read(r):
            excluded = set(r.providers.get_hidden_provider_ids())
            total = (r.channels.count_metadata_enrichment_candidates(excluded, stale_before)
                     if with_total else None)
            return (r.channels.select_metadata_enrichment_candidates(
                batch_size, excluded, stale_before), total)
        return self._read(read)

    def tmdb_candidates(self, channel_ids) -> list[dict]:
        """The queued ids that still need a TMDb id, from visible sources."""
        return self._read(lambda r: r.channels.select_tmdb_candidates_by_ids(
            channel_ids, set(r.providers.get_hidden_provider_ids())))

    def genre_backfill_candidates(self, limit: int) -> list[dict]:
        """Films still missing a genre, from visible sources."""
        return self._read(lambda r: r.channels.select_genre_backfill_candidates(
            limit, set(r.providers.get_hidden_provider_ids())))

    def fetch_targets(self, channel_ids) -> list[dict]:
        """``{"id", "source_id", "media_type", "provider_id"}`` for *channel_ids*,
        whatever their source's state (a repair names its rows)."""
        from streamselect.core.database import ChannelDB

        with self._db.session_scope(commit=False) as session:
            return [{"id": r[0], "source_id": r[1], "media_type": r[2], "provider_id": r[3]}
                    for r in session.query(ChannelDB.id, ChannelDB.source_id,
                                           ChannelDB.media_type, ChannelDB.provider_id)
                    .filter(ChannelDB.id.in_(list(channel_ids))).all()]

    def source_models(self, provider_ids) -> dict:
        """``{provider_id: Provider}`` for the sources that still exist."""
        def read(r):
            out = {}
            for pid in provider_ids:
                row = r.providers.get_by_id(pid)
                if row is not None:
                    out[pid] = r.providers.to_model(row)
            return out
        return self._read(read)

    # ── writes ────────────────────────────────────────────────────────────
    def record_metadata_success(self, channel_id: str) -> None:
        self._write(lambda r: r.channels.record_metadata_enrich_success(channel_id))

    def record_metadata_failure(self, channel_id: str, max_attempts: int) -> None:
        self._write(lambda r: r.channels.record_metadata_enrich_failure(channel_id, max_attempts))

    def apply_harvest(self, meta_by_id: dict) -> int:
        """Fill empty metadata from fetched detail blobs; the rows filled."""
        return self._write(lambda r: r.channels.apply_metadata_harvest(meta_by_id))

    def apply_tmdb(self, hits: dict, misses, meta_by_id: dict) -> int:
        """Store a batch's TMDb ids (and mark the misses), then fill empty metadata
        from the same blobs, in one transaction; the collapses the ids caused."""
        def write(r):
            collapses = r.channels.apply_tmdb_enrichment(hits, misses)
            r.channels.apply_metadata_harvest(meta_by_id)
            return collapses
        return self._write(write)

    def propagate_tmdb_from_siblings(self) -> int:
        """Give idless rows the TMDb id their title siblings carry; rows adopted."""
        return self._write(lambda r: r.channels.propagate_tmdb_from_title_siblings())
