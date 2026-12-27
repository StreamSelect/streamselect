"""Writing a source's catalogue: the database half of a refresh.

``ProviderLoadThread`` (``core/provider_loader.py``) fetches; this stores what it
fetched and derives from it — the upsert, special-content categorisation, prefix
detection, content tags, filter statistics — plus the account info and a
series' seasons and episodes. A mixin, so the phases stay methods of the thread
that runs them and report progress through its signal.
"""

from __future__ import annotations

from datetime import datetime

from loguru import logger

from streamselect.core.database import ChannelDB
from streamselect.core.db_lock import retry_on_lock
from streamselect.core.hash_headers import _parse_hash_header
from streamselect.core.repositories.channel_change_detection import diff_batch_for_upsert
from streamselect.core.repositories.channel_identity import repoint_queue_entries
from streamselect.core.repositories.channel_upsert import flush_channel_batch
from streamselect.core.repositories.queue import is_rename
from streamselect.core.sql_batching import fetch_in_chunks
from streamselect.data import title_reading
from streamselect.data.conditions.user_state import engaged_channel
from streamselect.data.title_years import span_text_column
from streamselect.data.user_state_settle import settle_after_refresh

# Columns written by the catalog loader on every channel upsert.
# On conflict (same `id`), ONLY these columns are updated — derived fields
# (detected_*, is_favorite, is_hidden, play_count, user_category, etc.) are
# left untouched so user data is preserved across provider refreshes.
#
# ``detected_tmdb_id``/``detected_rating``/``detected_added`` are the deliberate
# exceptions among the ``detected_*`` names: none is name-derived — they are
# provider facts captured from ``raw_data`` at ingestion (DB-4: rating/added can
# change over time, same as the tmdb id) — so they belong with the catalog
# columns and refresh alongside ``raw_data`` on every upsert, rather than being
# preserved like the name-derived detected_* fields.
_CATALOG_COLS: tuple[str, ...] = (
    "id",
    "source_id",
    "provider_id",
    "name",
    "stream_url",
    "category",
    "category_id",
    "logo_url",
    # Once dropped here (NULL everywhere, EPG tier-1 never fired); this list is now
    # checked against the Channel model (test_catalog_columns_cover_the_channel.py).
    "epg_channel_id",
    "media_type",
    "raw_data",
    "detected_tmdb_id",
    "detected_rating",
    "detected_added",
    "source_num",
    "source_category",
)

# The same set minus `id` — on conflict we update all catalog fields except the PK.
_CATALOG_UPDATE_COLS: tuple[str, ...] = tuple(c for c in _CATALOG_COLS if c != "id")

# Batch size for bulk upsert VALUES lists. SQLite ≥3.32 caps
# SQLITE_MAX_VARIABLE_NUMBER at 32766 (older builds: 999); ~15 catalog cols ×
# 500 rows = 7 500 params — well inside either limit, far fewer commits than every-100.
_STORE_BATCH = 500

# ---------------------------------------------------------------------------
# Progress bar phase bands
#
# Each tuple is (band_start_pct, band_end_pct) — inclusive on both ends.
# The bands are the SINGLE SOURCE OF TRUTH for all emit sites; update these
# constants to re-weight the bar, never the emit call sites.
#
# Rationale: the per-channel phases (categorize/prefix/tags) dominate
# wall-clock on large sources (tags alone ~10 min); fetch is network-bound
# and fast by comparison. Weighting reflects real time, not phase count.
#
# Sequence (non-decreasing): fetch → store → categorize → prefix → tags → done(100)
# ---------------------------------------------------------------------------
_BAND_FETCH      = (0,   15)   # network fetch (fast, variable)
_BAND_STORE      = (15,  22)   # bulk DB upsert
_BAND_CATEGORIZE = (22,  38)   # special-content classification
_BAND_PREFIX     = (38,  60)   # channel-prefix detection
_BAND_TAGS       = (60, 100)   # content-tag decomposer (largest wall-clock phase)



class CatalogStoreMixin:
    """The database phases of a refresh; mixed into ``ProviderLoadThread``."""

    #: Set by ``_store_channels`` for ``_update_prefixes_in_thread``: what the source's
    #: titles were last read with (None reads them all), and the rows now new or changed.
    _titles_mark: "title_reading.ReadingMark | None" = None
    _stored_ids: "frozenset[str] | set[str]" = frozenset()

    def _store_channels(self, session, channels: list, total: int) -> set[str]:
        """Bulk-upsert *channels* into the DB using SQLite's INSERT OR REPLACE semantics.

        Replaces the old per-row ``session.merge()`` + commit-every-100 approach.
        Key properties preserved:

        * **Order is maintained** — the per-channel loop runs in list order, so the
          stateful ``##...##`` hash-header logic (source_category/quality) stays correct.
        * **User/derived columns are preserved** — ``ON CONFLICT DO UPDATE`` only
          touches ``_CATALOG_UPDATE_COLS``; ``is_favorite``, ``play_count``,
          ``detected_*``, ``user_category``, etc. are untouched on existing rows.
        * **Short transaction windows** — ``autoflush=False`` (``no_autoflush``) holds
          the write lock only during each ``commit()``, letting concurrent provider-load
          threads interleave writes and avoid SQLITE_BUSY errors.
        * **Batch size** — ``_STORE_BATCH`` rows × 15 columns ≈ 7 500 SQL parameters,
          well within SQLite's 32 766 limit (and the legacy 999 limit too).
        * **DB-7 change gate** — an unchanged row skips the upsert and only
          gets ``last_seen_at`` touched (see ``_flush_batch``).

        Returns:
            DERIVE-1 — ids whose stored name/category/raw_data differed from the
            incoming row (see :func:`~streamselect.core.repositories.channel_change_detection.diff_batch_for_upsert`);
            never includes brand-new inserts.
        """
        batch: list[dict] = []
        processed = 0
        current_source_category: str | None = None
        header_group: str | None = None   # the provider group the ##…## row sits in
        changed_ids: set[str] = set()
        # Taken before the first write: a refresh that stops half-way leaves no mark,
        # so the next one reads every title instead of missing what this one stored.
        self._titles_mark = title_reading.take_mark(session, self.provider.id)
        self._stored_ids = set()

        # Snapshot BEFORE any upsert runs in this refresh. _flush_batch below
        # overwrites `name` (and every other catalog column) in place via
        # ON CONFLICT DO UPDATE, so the pre-refresh title only exists here —
        # taken after this point it would already read the NEW name and the
        # reuse comparison would always see "unchanged".
        engaged_before = self._snapshot_engaged_names(session)

        # ONE instant for the whole refresh, taken before the first write. Every
        # row this pass touches gets exactly this value, so "older than this" is
        # an unambiguous test for "the source stopped listing it" — a per-batch
        # now() would make the boundary drift across the run and leave the last
        # batch looking newer than the first.
        self._seen_at = datetime.utcnow()

        # DB-7: diff each batch against its stored rows before flushing it (gated).
        def _diff_and_flush(b: list[dict]) -> None:
            nonlocal changed_ids
            ch, un, rn = diff_batch_for_upsert(session, b, _CATALOG_UPDATE_COLS)
            changed_ids |= ch
            self._stored_ids |= {row["id"] for row in b} - un - rn
            self._flush_batch(session, b, seen_at=self._seen_at, unchanged_ids=un, renumbered_ids=rn)

        # Disable autoflush so writes only happen at each explicit commit().
        # Without this, ORM operations would trigger an autoflush before internal
        # SELECTs, holding the SQLite write lock across up to 100 items.  With
        # no_autoflush the write transaction only opens at commit() and closes
        # immediately, giving other providers interleave windows.
        with session.no_autoflush:
            for channel in channels:
                raw = channel.raw_data or {}
                source_num = raw.get("num")
                if source_num is not None:
                    try:
                        source_num = int(source_num)
                    except (ValueError, TypeError):
                        source_num = None

                # Detect ##...## positional category headers (live only).
                # This is stateful — the header applies to all subsequent live
                # channels until the next header.  Processing must stay in order.
                if channel.media_type == "live":
                    parsed = _parse_hash_header(channel.name)
                    if parsed is not None:
                        current_source_category = parsed[0] or None
                        header_group = channel.category
                        # The ##...## header is a positional *marker* labelling the
                        # channels that follow it — not real content (its "stream"
                        # is a bumper / few-second loop). Its label is already
                        # captured above, so skip storing it as a browsable channel.
                        processed += 1
                        continue

                # A header covers its own group and later groups that carry its
                # words ("SOCCER PPV" over "US| SOCCER PPV", "FR| SOCCER PPV");
                # the first unrelated group ends it. It never reset before, so
                # one header ran over 833 groups (many channels) on one source.
                if (channel.media_type == "live" and current_source_category
                        and channel.category != header_group
                        and current_source_category.upper() not in (channel.category or "").upper()):
                    current_source_category = None

                batch.append({
                    "id": channel.id,
                    "source_id": channel.source_id,
                    "provider_id": channel.provider_id,
                    "name": channel.name,
                    "stream_url": channel.stream_url,
                    "category": channel.category,
                    "category_id": channel.category_id,
                    "logo_url": channel.logo_url,
                    "epg_channel_id": channel.epg_channel_id,
                    "media_type": channel.media_type,
                    "raw_data": channel.raw_data,
                    "detected_tmdb_id": channel.detected_tmdb_id,
                    "detected_rating": channel.detected_rating,
                    "detected_added": channel.detected_added,
                    # Provenance marker for the enrichment funnel: 'list' means the id
                    # came straight from the provider's list row (Phase-1 harvest).  Set
                    # on INSERT only — it is NOT in _CATALOG_UPDATE_COLS, so a later
                    # 'fetched' / 'propagated' / 'none' marker survives every refresh.
                    "tmdb_enrich_state": "list" if channel.detected_tmdb_id else None,
                    "source_num": source_num,
                    "source_category": current_source_category if channel.media_type == "live" else None,
                })

                processed += 1
                if len(batch) >= _STORE_BATCH:
                    _diff_and_flush(batch)
                    batch.clear()
                    _ss, _se = _BAND_STORE
                    percent = int(_ss + (processed / total) * (_se - _ss)) if total else _se
                    self.progress.emit(percent, 100, f"Storing channels ({processed:,}/{total:,})...")

            # Flush the final partial batch
            if batch:
                _diff_and_flush(batch)
                batch.clear()

        # After the last flush, so both see the committed post-upsert names.
        self._report_recycled_ids(session, engaged_before)
        settle_after_refresh(session, self.provider.id)
        return changed_ids

    def _snapshot_engaged_names(self, session) -> dict[str, str]:
        """Return ``{channel_id: name}`` for this provider's engaged channels.

        "Engaged" = ``data.conditions.user_state.engaged_channel``, the one definition. Bounded by how much
        the user has touched (hundreds), never by catalog size — this runs on
        every refresh of a 240k-row catalog.

        Args:
            session: An active database session.

        Returns:
            Mapping of channel id to the name stored BEFORE this refresh's upsert.
        """
        return dict(session.query(ChannelDB.id, ChannelDB.name).filter(
            ChannelDB.provider_id == self.provider.id, engaged_channel(ChannelDB)).all())

    def _report_recycled_ids(self, session, before: dict[str, str]) -> None:
        """Warn for every engaged channel whose title changed during this refresh.

        A different title on a preserved id (by ``queue.is_rename``: not a re-listing
        with more detail, not an event's LIVE → ENDED) means the provider recycled
        the ``stream_id``, so the user's favorite / queue entry / rating now points
        at something they never chose. This only reports.

        Args:
            session: An active database session.
            before: The pre-refresh snapshot from :meth:`_snapshot_engaged_names`.
        """
        if not before:
            return

        ids = list(before.keys())
        # Chunked through the shared IN(...) chokepoint (F16, the design notes)
        # rather than a private loop — same 500-per-chunk default as
        # sql_batching.CHUNK_SIZE, which this used to duplicate verbatim.
        after_rows = fetch_in_chunks(
            lambda chunk: session.query(ChannelDB.id, ChannelDB.name)
                                  .filter(ChannelDB.id.in_(chunk))
                                  .all(),
            ids,
        )
        after: dict[str, str] = dict(after_rows)

        changed = [(cid, old, after[cid]) for cid, old in before.items()
                   if after.get(cid) not in (None, old) and not is_rename(old, after[cid])]

        for cid, old, new in changed:
            logger.warning(
                "STREAM-ID REUSE: provider={!r} channel_id={!r} title CHANGED on this refresh "
                "(queue and rating follow the id; user_state_settle decides the rest): {!r} -> {!r}",
                self.provider.name, cid, old, new,
            )

        if changed:
            logger.warning(
                "STREAM-ID REUSE: {} engaged channel(s) on provider={!r} now point at "
                "different content after this refresh.",
                len(changed), self.provider.name,
            )

    @staticmethod
    def _flush_batch(
        session, batch: list[dict], *, seen_at=None, **gates: frozenset[str] | set[str],
    ) -> None:
        """See ``channel_upsert.flush_channel_batch``. One batch is one upsert plus
        its commit, so after a rollback it re-runs cleanly on a lock (D17). *gates*
        are ``flush_channel_batch``'s ``unchanged_ids``/``renumbered_ids``."""
        retry_on_lock("catalogue batch", lambda: flush_channel_batch(
            session, batch, _CATALOG_UPDATE_COLS, seen_at=seen_at, **gates),
            before_retry=session.rollback)

    def _categorize_special_content(self) -> None:
        """Categorize PPV / Events / Sports for uncategorized channels from this provider.

        Only processes channels where special_view IS NULL so subsequent refreshes
        of the same provider are fast.  All providers are always included in the
        queries — this scopes to the just-loaded provider to bound the work.

        Channels are processed in ID-based batches (mirroring update_detected_prefixes)
        so at most _CATEGORIZE_BATCH full ORM objects reside in memory at once instead
        of the entire provider channel set (up to ~300k rows).
        """
        from streamselect.core.special_content import update_channel_special_content

        _CATEGORIZE_BATCH = 2000

        session = self.db.get_session()
        try:
            # Fetch only IDs first — avoids loading raw_data for all channels upfront.
            query = session.query(ChannelDB.id).filter(
                ChannelDB.provider_id == self.provider.id, ChannelDB.special_view.is_(None))
            if self._media_scope:
                query = query.filter(ChannelDB.media_type.in_(self._media_scope))
            ids = [row[0] for row in query.all()]

            if not ids:
                return

            n = len(ids)
            logger.info(
                f"Categorizing special content for {n:,} uncategorized "
                f"channels from '{self.provider.name}'"
            )

            updated = 0
            processed = 0

            for batch_start in range(0, n, _CATEGORIZE_BATCH):
                chunk_ids = ids[batch_start : batch_start + _CATEGORIZE_BATCH]
                channels = session.query(ChannelDB).filter(
                    ChannelDB.id.in_(chunk_ids),
                ).all()

                for channel in channels:
                    if update_channel_special_content(channel):
                        updated += 1
                    processed += 1

                is_last_batch = (batch_start + _CATEGORIZE_BATCH) >= n
                session.commit()
                if not is_last_batch:
                    session.expunge_all()

                _cs, _ce = _BAND_CATEGORIZE
                pct = int(_cs + (processed / n) * (_ce - _cs))
                self.progress.emit(
                    pct, 100,
                    f"Categorizing content ({processed:,}/{n:,})…",
                )

            logger.info(
                f"Special content: {updated:,} channels categorized "
                f"(PPV/Events/Sports) for '{self.provider.name}'"
            )
        except Exception as e:
            session.rollback()
            logger.error(f"Failed to categorize special content: {e}")
        finally:
            session.close()

    def _try_emit_progress(self, cur: int, tot: int, msg: str) -> None:
        """Emit progress, swallowing the RuntimeError raised when the QThread
        super().__init__() was not called (unit-test ``__new__`` construction path).
        """
        try:
            self.progress.emit(cur, tot, msg)
        except RuntimeError:
            pass  # test-only: QObject.__init__ not called via ProviderLoadThread.__new__

    def _live_config(self):
        """The user's settings, read once per refresh; None when they cannot be read."""
        if "_loaded_config" not in self.__dict__:
            from streamselect.core.config import Config
            try:
                # Config.load() returns (Config, migrated_bool) — take the Config only.
                self._loaded_config = Config.load()[0]
            except Exception as e:
                logger.warning("refresh: could not load the settings: {}", e)
                self._loaded_config = None
        return self._loaded_config

    def _update_prefixes_in_thread(self) -> None:
        """Read the titles this refresh stored: the new and changed ones, or every one
        when what they are read with has changed (``data/title_reading.py``).

        Emits per-batch progress in the 87–93 band so the active notification bar
        advances continuously through the prefix-detection phase instead of sitting
        frozen at 87%.
        """
        from streamselect.core.config import Config
        from streamselect.core.repositories import RepositoryFactory

        _BAND_START, _BAND_END = _BAND_PREFIX

        def _progress_cb(done: int, total: int) -> None:
            if total > 0:
                band_pct = int(_BAND_START + (done / total) * (_BAND_END - _BAND_START))
                self._try_emit_progress(
                    band_pct, 100,
                    f"Detecting prefixes ({done:,} / {total:,} channels)…",
                )

        config = self._live_config()
        session = self.db.get_session()
        try:
            repos = RepositoryFactory(session)
            pid, kept = self.provider.id, self._titles_mark
            mark = title_reading.ReadingMark(title_reading.reading_inputs(
                session, pid, self._separators, config or Config()), datetime.now())
            ids = None
            if kept is not None and kept.inputs == mark.inputs:
                ids = title_reading.titles_to_read(session, pid, self._stored_ids, kept.at)
                logger.info(f"Title reading: {len(ids):,} new or changed titles")
            updated = repos.channels.update_detected_prefixes(
                provider_id=self.provider.id,
                separators=self._separators,
                progress_cb=_progress_cb,
                media_types=self._media_scope,
                config=config,
                channel_ids=ids,
                between_copies=True,
            )
            logger.info(f"Prefix detection: updated {updated:,} channels")
            # A recycled id now naming a different title must not keep the old title's
            # stream measurement (or its tags).
            if self._changed_detected_ids:
                repos.stream_info.invalidate_changed(self._changed_detected_ids)
            # A live-only refresh that read only live rows has not read the rest.
            if ids is not None or not self._media_scope:
                title_reading.put_mark(session, pid, mark)

            # Content refreshed → clear the provider-native tmdb enrichment marker
            # for this source so the next background pass re-attempts its idless
            # rows against the (possibly changed) catalog. Only the generated
            # marker is touched. See tmdb_enrichment_manager.py.
            reset = repos.channels.reset_tmdb_enrich_state(self.provider.id)
            if reset:
                logger.info(f"tmdb_enrich: reset attempt marker for {reset:,} rows")
        except Exception as e:
            logger.error(f"Prefix detection failed: {e}")
        finally:
            session.close()

    def _update_tags_in_thread(self) -> None:
        """Run the tag decomposer over this provider's channels and persist content_tags.

        Incremental via ``tag_fingerprint``
        ------------------------------------
        A fingerprint (short SHA-256 hex) of the eight decomposer feeder fields is
        stored on each ``ChannelDB`` row after a successful tag pass.  On subsequent
        refreshes, channels whose feeder fields have not changed (fingerprint matches)
        are skipped entirely — no delete/re-tag.  Only new rows (NULL fingerprint) or
        channels with changed fields are processed.

        The first refresh after this code is deployed re-tags all rows (populating
        fingerprints); every refresh after touches only the delta.

        Defer during migration
        ----------------------
        If a ``TagBackfillTask`` is currently running, this hook returns immediately.
        The backfill is already re-tagging every channel — adding a concurrent writer
        risks ``database is locked`` errors and is redundant work.

        Mirrors the batching strategy of ``TagBackfillTask._process_batch``:
        - Fetches only channel IDs for this provider first (no full ORM materialisation).
        - Processes channels in ``_TAG_BATCH`` chunks, each inside its own
          ``session_scope`` so the write transaction is short-lived.
        - Within each chunk queries only the columns needed by ``_collect_tags`` plus
          ``tag_fingerprint`` (column-only projection, no JSON blobs for channels that
          have none).
        - Calls ``repos.tags.delete_generated_for_channel`` before re-deriving, matching
          the backfill's non-destructive contract (user tags survive).

        This means every source refresh keeps ``content_tags`` current without waiting
        for a version-bumped re-backfill.
        """
        import hashlib

        from streamselect.core.database import ChannelDB
        from streamselect.data.category_headings import headings_by_provider
        from streamselect.core.migrations.tag_backfill import _collect_tags, is_backfill_active
        from streamselect.core.repositories import RepositoryFactory
        from sqlalchemy import text as _text

        _TAG_BATCH: int = 500
        _YIELD_SIZE: int = 2_000

        # Defer entirely while the one-time backfill migration is running.
        # The backfill re-tags every channel, so per-refresh tagging is redundant
        # and a third concurrent SQLite writer risks locking errors.
        if is_backfill_active():
            logger.info(
                "_update_tags_in_thread: TagBackfillTask is running — deferring "
                "per-refresh tagging for '{}' (backfill will cover all channels)",
                self.provider.name,
            )
            return

        config = self._live_config()
        if config is None:
            logger.warning("_update_tags_in_thread: no settings — skipping")
            return

        # Step 1: collect IDs for just-loaded provider (column-only, no ORM objects).
        try:
            with self.db.session_scope(commit=False) as session:
                id_query = session.query(ChannelDB.id).filter(ChannelDB.provider_id == self.provider.id)
                if self._media_scope:
                    id_query = id_query.filter(ChannelDB.media_type.in_(self._media_scope))
                id_rows = id_query.yield_per(_YIELD_SIZE).all()
                headings = headings_by_provider(session, self.provider.id).get(self.provider.id, frozenset())
            channel_ids: list[str] = [r[0] for r in id_rows]
        except Exception as e:
            logger.error("_update_tags_in_thread: ID fetch failed: {}", e)
            return

        total = len(channel_ids)
        if total == 0:
            return

        logger.info(
            "_update_tags_in_thread: computing tags for {:,} channels from '{}'",
            total,
            self.provider.name,
        )

        def _compute_fingerprint(
            name: str | None,
            category: str | None,
            source_category: str | None,
            detected_prefix: str | None,
            detected_quality: str | None,
            detected_region: str | None,
            detected_year: str | None,
            genre: str | None,
        ) -> str:
            """Return a short SHA-256 hex digest of the decomposer feeder fields."""
            key = "|".join([
                name or "",
                category or "",
                source_category or "",
                detected_prefix or "",
                detected_quality or "",
                detected_region or "",
                detected_year or "",
                genre or "",
            ])
            return hashlib.sha256(key.encode()).hexdigest()[:16]

        done = 0
        skipped = 0
        for batch_start in range(0, total, _TAG_BATCH):
            chunk = channel_ids[batch_start : batch_start + _TAG_BATCH]
            try:
                with self.db.session_scope() as session:
                    repos = RepositoryFactory(session)

                    # Columns only: every _collect_tags feeder, plus tag_fingerprint
                    # (and name, which ingestion may change) for the skip check.
                    rows = (
                        session.query(
                            ChannelDB.id,
                            ChannelDB.name,
                            ChannelDB.category,
                            ChannelDB.source_category,
                            ChannelDB.detected_prefix,
                            ChannelDB.detected_quality,
                            ChannelDB.detected_region,
                            span_text_column(ChannelDB),   # first-last: decade tags cover the span
                            ChannelDB.raw_data,
                            ChannelDB.tag_fingerprint,
                            ChannelDB.media_type,
                            ChannelDB.detected_audio,
                            ChannelDB.detected_name_cast,
                            ChannelDB.detected_collection,
                        )
                        .filter(ChannelDB.id.in_(chunk))
                        .yield_per(_YIELD_SIZE)
                        .all()
                    )

                    # Collected across the batch, written in three statements
                    # after the loop rather than three per channel.
                    fingerprint_updates: list[tuple[str, str]] = []
                    retag_ids: list[str] = []
                    tag_map: dict[str, list] = {}

                    for row in rows:
                        (
                            channel_id,
                            name,
                            category,
                            source_category,
                            detected_prefix,
                            detected_quality,
                            detected_region,
                            detected_year,
                            raw_data,
                            stored_fingerprint,
                            media_type,
                            detected_audio,
                            detected_name_cast,
                            detected_collection,
                        ) = row

                        genre = (raw_data or {}).get("genre") if raw_data else None
                        current_fp = _compute_fingerprint(
                            name,
                            category,
                            source_category,
                            detected_prefix,
                            detected_quality,
                            detected_region,
                            detected_year,
                            genre,
                        )

                        if current_fp == stored_fingerprint:
                            # Feeder fields unchanged — skip re-tagging.
                            skipped += 1
                            continue

                        # Scrub only generated tags (one bulk DELETE after the loop).
                        retag_ids.append(channel_id)

                        all_tags = _collect_tags(
                            config=config,
                            name=name,
                            category=category,
                            source_category=source_category,
                            detected_prefix=detected_prefix,
                            detected_quality=detected_quality,
                            detected_region=detected_region,
                            detected_year=detected_year,
                            raw_data=raw_data,
                            media_type=media_type,
                            detected_audio=detected_audio,
                            detected_name_cast=detected_name_cast,
                            detected_collection=detected_collection,
                            category_headings=headings,
                        )

                        if all_tags:
                            tag_map[channel_id] = all_tags

                        fingerprint_updates.append((channel_id, current_fp))

                    # Three statements per BATCH, not per channel — this used
                    # to be ~many round-trips per 500 channels, on every source
                    # refresh. Order holds: each channel's generated links are
                    # only touched by its own delete, and all deletes precede
                    # all writes. Measured in tests/test_tag_write_batching.py.
                    if retag_ids:
                        repos.tags.delete_generated_for_channels(retag_ids)
                    if tag_map:
                        repos.tags.set_content_tags_bulk(tag_map, source="generated")
                    if fingerprint_updates:
                        session.execute(
                            _text(
                                "UPDATE channels SET tag_fingerprint = :fp WHERE id = :id"
                            ),
                            [{"fp": fp, "id": cid} for cid, fp in fingerprint_updates],
                        )

            except Exception as e:
                logger.error(
                    "_update_tags_in_thread: batch {}-{} failed: {}",
                    batch_start,
                    batch_start + len(chunk),
                    e,
                )
                continue

            done = batch_start + len(chunk)
            logger.debug(
                "_update_tags_in_thread: committed tags for channels {}-{}",
                batch_start,
                done,
            )

            # Emit per-batch progress in the _BAND_TAGS range so the active
            # notification bar creeps forward during the long tagging phase
            # (largest wall-clock phase for big providers).
            _TAG_BAND_START, _TAG_BAND_END = _BAND_TAGS
            band_pct = int(_TAG_BAND_START + (done / total) * (_TAG_BAND_END - _TAG_BAND_START))
            self._try_emit_progress(
                band_pct, 100,
                f"Tagging {done:,} / {total:,} channels…",
            )

        tagged = total - skipped
        logger.info(
            "_update_tags_in_thread: tagged {:,} channels ({:,} skipped, unchanged) for '{}'",
            tagged,
            skipped,
            self.provider.name,
        )

    def _store_catalog(self, channels: list, total: int) -> None:
        """Store a fetched catalogue, re-point queue entries, then prune what the
        source stopped listing. Raises (after a rollback) when the store fails."""
        session = self.db.get_session()

        try:
            self._changed_detected_ids = self._store_channels(session, channels, total)
            repoint_queue_entries(session, self.provider.id)
            self.progress.emit(_BAND_STORE[1], 100, f"Stored {total:,} channels")

            # Only now that the whole catalog stored cleanly: drop the rows this
            # source has stopped listing. Inside the try and AFTER the store, so a
            # fetch that raised takes the rollback path and deletes nothing —
            # a partial list must never be read as "everything else is gone".
            #
            # `total` is the belt to that braces: a source answering with an empty
            # list is a failure wearing a success's clothes, and pruning on it
            # would erase the catalog. prune_vanished_channels applies a further
            # ceiling for the truncated-but-non-empty case.
            #
            # LIVE-1: a live_only pass never fetched VOD/series at all, so a
            # prune here would read every untouched VOD/series row as "the
            # source stopped listing it" and delete the catalog out from under
            # itself. Skipped entirely for this kind — rows simply are not
            # last_seen-restamped by this pass (existing aging semantics; no
            # deletes), and a later FULL refresh prunes normally.
            if total and self.kind == "full":
                from streamselect.core.repositories.channel import ChannelRepository
                pruned = ChannelRepository(session).prune_vanished_channels(
                    self.provider.id, self._seen_at, {ch.media_type for ch in channels})
                if pruned["channels"]:
                    logger.info(
                        "{}: pruned {:,} channel(s) the source no longer lists "
                        "(+{:,} metadata, {:,} tags, {:,} EPG rows)",
                        self.provider.name, pruned["channels"],
                        pruned["metadata"], pruned["content_tags"],
                        pruned["epg_by_channel"])

        except Exception as e:
            session.rollback()
            logger.error(f"Database error during provider load: {e}")
            raise
        finally:
            session.close()

    def _store_account_info(self, info: dict) -> "str | None":
        """Keep the account details a refresh fetched; the source's name, or None
        when it is gone."""
        from streamselect.data.layer import Data

        return Data(self.db).sources.store_account_info(self.provider.id, info, touch=False)
