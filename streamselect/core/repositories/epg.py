"""EPG repository — queries against the epg_programmes table."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, insert
from sqlalchemy.orm import Session

from streamselect.core import write_gate
from streamselect.core.database import EpgProgramDB, ChannelDB
from streamselect.core.epg_utils import now_utc as _now_utc
from streamselect.core.epg_utils import contiguous_guide_end as _contiguous_guide_end
from streamselect.core.guide_shows import WholeWords, says
from streamselect.core.repositories.guide_generation import guide_changed
from streamselect.core.repositories.epg_watchlist import EpgWatchlistMixin, _scope_programmes
from streamselect.core.sql_batching import fetch_in_chunks
from streamselect.data.conditions.text import like_ci


#: Rows deleted per transaction by :func:`delete_programmes_chunked`.
#: many measured a worst-case 0.90s lock hold on a 3 GB database.
DELETE_CHUNK = 5000


def delete_programmes_chunked(
    session: Session, *criteria, chunk: int = DELETE_CHUNK
) -> int:
    """Delete matching EPG programmes a bounded chunk at a time, committing each.

    **Every delete on this table routes through here.** One unbounded ``DELETE``
    is the longest write lock this application takes, and SQLite has exactly one
    writer: clearing many programmes off a 3 GB database measured **69.3s**
    holding the write lock, against a 30s ``busy_timeout``. Everything else that
    wanted to write during that window failed outright — a provider refresh lost
    2.5 minutes of work mid-upsert, and ``persist_url_stats`` dropped its stats.

    Chunking wins on *both* axes, so there is no tradeoff to weigh: worst single
    lock hold 69.3s -> **0.90s**, and total 69.3s -> **43.4s**, because
    ``auto_vacuum=FULL`` repacks far fewer pages per commit.

    The trap this closes: :class:`EpgManager` runs one worker so no other *EPG*
    write races a delete (the project rules#epg-manager-internals), and that invariant is
    real — but it says nothing about ``ProviderLoadThread`` or ``SeriesMonitor``,
    which are separate single-writer pools with no serialization *between* them.
    Each subsystem was serialized against itself and none against the others.

    Args:
        session: Session to delete on. Committed once per chunk — that commit is
            the point, since it is what releases the write lock.
        *criteria: SQLAlchemy filter criteria selecting the rows to delete.
            Passing none deletes every programme.
        chunk: Maximum rows deleted per transaction.

    Returns:
        Total number of rows deleted.
    """
    total = 0
    while True:
        ids = [
            row[0]
            for row in session.query(EpgProgramDB.id).filter(*criteria).limit(chunk)
        ]
        if not ids:
            return total
        # The app's background-write gate per chunk, not per call: a caller
        # holding it around the whole delete kept every other background writer
        # waiting for the full run (the guide store, 2026-11-17).
        with write_gate.background_write_gate():
            session.query(EpgProgramDB).filter(EpgProgramDB.id.in_(ids)).delete(
                synchronize_session=False
            )
            session.commit()
        guide_changed()
        total += len(ids)


def swap_programmes(session: Session, old_ids: list[int], rows: list[dict]) -> None:
    """Put *rows* in place of the programmes *old_ids*, in one write.

    A reader sees the old ones or the new ones, never neither. The write lock is held
    for the whole swap, so past :data:`DELETE_CHUNK` rows either way (one channel with
    thousands of programmes: a broken feed) it takes several writes instead.
    """
    for start in range(0, max(len(old_ids), len(rows)), DELETE_CHUNK):
        gone, fresh = (part[start:start + DELETE_CHUNK] for part in (old_ids, rows))
        with write_gate.background_write_gate():
            if gone:
                session.query(EpgProgramDB).filter(EpgProgramDB.id.in_(gone)).delete(
                    synchronize_session=False)
            if fresh:
                # Plain rows through a Core INSERT, not ORM objects: 5.4 s instead of
                # 8.8 s for a 288,213-programme guide (measured 2026-11-17).
                session.execute(insert(EpgProgramDB), fresh)
            session.commit()


_SAID_IN = (EpgProgramDB.channel_db_id, EpgProgramDB.title, EpgProgramDB.description)


def _says(words: str, named, ids):
    """The condition "its title or description has *words*, or it is on one of *named*"."""
    like = f"%{words}%"
    found = like_ci(EpgProgramDB.title, like, escaped=False) | like_ci(EpgProgramDB.description, like, escaped=False)
    mine = [cid for cid in ids if cid in named]
    return found | EpgProgramDB.channel_db_id.in_(mine) if mine else found


def _really_say(rows: list, words: str, named=frozenset()) -> list:
    """Those of *rows* (with title, description and channel_db_id) that a search for whole
    words found: SQL finds the letters anywhere, and has no way to ask where a word ends."""
    if not isinstance(words, WholeWords):
        return rows
    return [r for r in rows if r.channel_db_id in named or says(r.title or "", words) or says(r.description or "", words)]


class EpgRepository(EpgWatchlistMixin):
    """Repository for EPG programme data access."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Current & upcoming
    # ------------------------------------------------------------------

    def get_current_programs(
        self,
        provider_ids: list[str],
        dismissed_channel_ids: set[str] | None = None,
        lang_code: str = "",
        hidden_titles: list[str] | None = None,
        hidden_channel_ids: list[str] | None = None,
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> list[EpgProgramDB]:
        """Programmes airing right now across the given providers.

        Only returns entries that have a matched channel (channel_db_id IS NOT NULL)
        so callers know they are playable.

        Args:
            provider_ids: Feed-provider IDs whose XMLTV supplies the programmes.
            excluded_channel_provider_ids: When truthy, programmes whose matched
                ChannelDB row belongs to one of these provider IDs are excluded.
                This is the channel-side scoping complement to the feed-side
                ``provider_ids`` filter — it prevents disabled-source channels
                from appearing when another source's EPG feed happens to match
                them cross-provider.  ``None`` / empty preserves existing behaviour.
        """
        now = _now_utc()
        query = self.session.query(EpgProgramDB).filter(
            EpgProgramDB.provider_id.in_(provider_ids),
            EpgProgramDB.start_time <= now,
            EpgProgramDB.stop_time  >  now,
            EpgProgramDB.channel_db_id.isnot(None),
        )

        query = _scope_programmes(
            query,
            excluded_provider_ids=excluded_channel_provider_ids,
            lang_code=lang_code,
        )

        if dismissed_channel_ids:
            query = query.filter(
                ~EpgProgramDB.channel_db_id.in_(dismissed_channel_ids)
            )

        if hidden_titles:
            query = query.filter(~EpgProgramDB.title.in_(hidden_titles))

        if hidden_channel_ids:
            query = query.filter(~EpgProgramDB.channel_db_id.in_(hidden_channel_ids))

        return query.order_by(EpgProgramDB.start_time).all()

    # ------------------------------------------------------------------
    # The schedule
    # ------------------------------------------------------------------

    def get_starting_between(self, provider_ids: list[str], channel_db_ids: list[str], start: datetime,
                             end: datetime, words: str = "", named=frozenset()) -> list[EpgProgramDB]:
        """The programmes that start from *start* up to *end* (UTC-naive) on these channels,
        by start time. With *words*, only those whose title or description has them, and
        every one on the channels in *named*."""
        def read(ids):
            query = self.session.query(EpgProgramDB).filter(
                EpgProgramDB.provider_id.in_(provider_ids), EpgProgramDB.channel_db_id.in_(ids),
                EpgProgramDB.start_time >= start, EpgProgramDB.start_time < end)
            return _really_say(query.filter(_says(words, named, ids)).all(), words, named) if words else query.all()
        return sorted(fetch_in_chunks(read, sorted(channel_db_ids)), key=lambda p: (p.start_time, p.id))

    def times_saying(self, provider_ids: list[str], channel_db_ids, words: str,
                     starting: datetime | None = None, _now: datetime | None = None) -> list[tuple[datetime, datetime]]:
        """When each programme with *words* in its title or description is on, now or later
        (from *starting* on when given), on these channels."""
        said_in = _SAID_IN if isinstance(words, WholeWords) else ()

        def read(ids):
            query = self.session.query(EpgProgramDB.start_time, EpgProgramDB.stop_time, *said_in).filter(
                EpgProgramDB.provider_id.in_(provider_ids), EpgProgramDB.channel_db_id.in_(ids),
                EpgProgramDB.stop_time > (_now or _now_utc()), _says(words, frozenset(), ids))
            query = query.filter(EpgProgramDB.start_time >= starting) if starting else query
            return _really_say(query.all(), words) if said_in else query.distinct().all()
        return list(dict.fromkeys((r.start_time, r.stop_time) for r in fetch_in_chunks(read, sorted(channel_db_ids))))

    def channels_with_guide(self, provider_ids: list[str], channel_db_ids=None, words: str = "",
                            named=frozenset(), excluded_channel_provider_ids=None,
                            starting: datetime | None = None, _now: datetime | None = None) -> set[str]:
        """The channels something is on, now or later. *channel_db_ids* narrows which are
        asked about, *words* and *named* as in :meth:`get_starting_between`; *starting* counts
        only what starts from then on."""
        base = self.session.query(EpgProgramDB.channel_db_id).filter(
            EpgProgramDB.provider_id.in_(provider_ids), EpgProgramDB.channel_db_id.isnot(None),
            EpgProgramDB.stop_time > (_now or _now_utc()))
        if starting is not None:
            base = base.filter(EpgProgramDB.start_time >= starting)
        if channel_db_ids is None:
            scoped = _scope_programmes(base, excluded_provider_ids=excluded_channel_provider_ids)
            return {cid for (cid,) in scoped.distinct()}

        def read(ids):
            query = base.filter(EpgProgramDB.channel_db_id.in_(ids))
            if isinstance(words, WholeWords):
                found = query.filter(_says(words, named, ids)).with_entities(*_SAID_IN)
                return _really_say(found.all(), words, named)
            return (query.filter(_says(words, named, ids)) if words else query).distinct().all()
        return {row.channel_db_id for row in fetch_in_chunks(read, sorted(channel_db_ids))}

    def get_contiguous_guide_end(
        self,
        provider_ids: list[str],
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
        _now: datetime | None = None,
    ) -> datetime | None:
        """Last guide time the selected sources cover *contiguously* from now.

        Unlike ``ProviderDB.epg_data_end`` (the max stop_time anywhere — which a
        single deep channel inflates), this walks the actual matched programmes for
        the scoped sources and stops at the first coverage hole. So when a feed is
        missing tonight's late-night block, What's On honestly offers times up to
        the hole instead of claiming it "reaches tomorrow".

        Filler (multi-day placeholder) programmes are excluded so they can't bridge
        a real gap. Time math is delegated to ``epg_utils.contiguous_guide_end``.

        Args:
            provider_ids: Feed-provider IDs whose XMLTV supplies the programmes.
            excluded_channel_provider_ids: Channel-side scoping — drop programmes
                whose matched ChannelDB row belongs to a hidden provider (mirrors
                ``get_schedule`` so coverage matches what Browse actually lists).
            _now: Reference "now" (UTC-naive); defaults to ``now_utc``.

        Returns:
            The last contiguous stop_time (UTC-naive), or ``None`` when the scoped
            sources have no matched programme ending after now.
        """
        now = _now or _now_utc()
        query = self.session.query(
            EpgProgramDB.start_time, EpgProgramDB.stop_time
        ).filter(
            EpgProgramDB.provider_id.in_(provider_ids),
            EpgProgramDB.channel_db_id.isnot(None),
            EpgProgramDB.stop_time > now,
        )
        query = _scope_programmes(
            query, excluded_provider_ids=excluded_channel_provider_ids
        )
        # Most channels change over on the hour or the half: a tenth as many pairs.
        spans = [(row.start_time, row.stop_time) for row in query.distinct()]
        return _contiguous_guide_end(spans, _now=now)

    def get_guide_bounds(
        self,
        provider_ids: list[str],
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> tuple[datetime | None, datetime | None]:
        """Earliest and latest programme start for the scoped, playable sources.

        Scoping mirrors :meth:`get_schedule` —
        ``provider_ids`` (feed side), ``channel_db_id IS NOT NULL`` (playable only),
        and ``excluded_channel_provider_ids`` (hidden-provider channel-side scoping).

        Args:
            provider_ids: Feed-provider IDs whose XMLTV supplies the programmes.
            excluded_channel_provider_ids: Channel-side scoping — drop programmes
                whose matched ChannelDB row belongs to a hidden provider.

        Returns:
            ``(min_start_time, max_start_time)`` UTC-naive, or ``(None, None)`` when
            the scoped sources have no matched programmes.
        """
        if not provider_ids:
            return None, None
        # Each source's two ends, read from the ends of ix_epg_programmes_airing: a
        # min()/max() over the whole guide looked at every programme (2026-12-26).
        ends = []
        for provider_id in provider_ids:
            query = _scope_programmes(
                self.session.query(EpgProgramDB.start_time).filter(
                    EpgProgramDB.provider_id == provider_id, EpgProgramDB.channel_db_id.isnot(None)),
                excluded_provider_ids=excluded_channel_provider_ids)
            for order in (EpgProgramDB.start_time.asc(), EpgProgramDB.start_time.desc()):
                ends += [start for (start,) in query.order_by(order).limit(1)]
        return (min(ends), max(ends)) if ends else (None, None)

    # ------------------------------------------------------------------
    # Recommendations
    # ------------------------------------------------------------------

    def get_recommendations(
        self,
        patterns: list[str],
        dismissed_ids: set[str],
        provider_ids: list[str],
        limit: int = 10,
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> list[tuple[str, str, int]]:
        """Channels with the most upcoming programmes matching watchlist patterns.

        Excludes channels already in dismissed_ids and channels with no
        channel_db_id (unplayable).

        Args:
            excluded_channel_provider_ids: When truthy, excludes programmes
                whose matched ChannelDB row belongs to one of these provider IDs.

        Returns:
            List of (channel_db_id, channel_name, match_count) sorted by
            match_count descending.
        """
        if not patterns:
            return []

        now = _now_utc()
        cutoff = now + timedelta(hours=168)

        from sqlalchemy import or_
        pattern_conditions = [
            like_ci(EpgProgramDB.title, f"%{p}%", escaped=False) for p in patterns
        ]

        query = (
            self.session.query(
                EpgProgramDB.channel_db_id,
                func.count(EpgProgramDB.id).label("cnt"),
            )
            .filter(
                EpgProgramDB.provider_id.in_(provider_ids),
                EpgProgramDB.channel_db_id.isnot(None),
                EpgProgramDB.start_time >= now,
                EpgProgramDB.start_time <= cutoff,
                or_(*pattern_conditions),
            )
        )

        query = _scope_programmes(
            query, excluded_provider_ids=excluded_channel_provider_ids
        )

        rows = (
            query
            .group_by(EpgProgramDB.channel_db_id)
            .order_by(func.count(EpgProgramDB.id).desc())
            .limit(limit * 3)  # oversample to allow dismissed filtering
            .all()
        )

        results: list[tuple[str, str, int]] = []
        seen_ids: set[str] = set(dismissed_ids)

        for channel_db_id, cnt in rows:
            if channel_db_id in seen_ids:
                continue
            seen_ids.add(channel_db_id)

            # Look up channel name
            channel = self.session.query(ChannelDB).filter_by(id=channel_db_id).first()
            name = channel.name if channel else channel_db_id
            results.append((channel_db_id, name, cnt))

            if len(results) >= limit:
                break

        return results

    def get_programmes_between(self, channel_db_ids: list[str], start: datetime,
                               end: datetime) -> list[EpgProgramDB]:
        """Every programme on these channels that is on at some point from *start* to
        *end* (UTC-naive), by start time."""
        if not channel_db_ids:
            return []
        return (
            self.session.query(EpgProgramDB)
            .filter(EpgProgramDB.channel_db_id.in_(list(channel_db_ids)),
                    EpgProgramDB.stop_time > start, EpgProgramDB.start_time < end)
            .order_by(EpgProgramDB.start_time)
            .all()
        )

    # ------------------------------------------------------------------
    # Per-channel schedule (for details pane agenda)
    # ------------------------------------------------------------------

    def get_now_for_channel(self, channel_db_id: str) -> EpgProgramDB | None:
        """Return the programme currently airing on a specific channel, or None."""
        now = _now_utc()
        return (
            self.session.query(EpgProgramDB)
            .filter(
                EpgProgramDB.channel_db_id == channel_db_id,
                EpgProgramDB.start_time <= now,
                EpgProgramDB.stop_time > now,
            )
            .order_by(EpgProgramDB.start_time.desc())  # most recently started wins if overlap
            .first()
        )

    def get_schedule_for_channel(
        self,
        channel_db_id: str,
        from_time: datetime | None = None,
        hours_ahead: int = 8,
    ) -> list[EpgProgramDB]:
        """Return upcoming programmes on a specific channel ordered by start_time."""
        start = from_time if from_time is not None else _now_utc()
        cutoff = start + timedelta(hours=hours_ahead)
        return (
            self.session.query(EpgProgramDB)
            .filter(
                EpgProgramDB.channel_db_id == channel_db_id,
                EpgProgramDB.stop_time > start,
                EpgProgramDB.start_time < cutoff,
            )
            .order_by(EpgProgramDB.start_time)
            .limit(12)
            .all()
        )

    # ------------------------------------------------------------------
    # Meta / maintenance
    # ------------------------------------------------------------------

    def count_by_providers(self, provider_ids: list[str]) -> int:
        """Total programme rows across multiple providers."""
        if not provider_ids:
            return 0
        return (
            self.session.query(EpgProgramDB)
            .filter(EpgProgramDB.provider_id.in_(provider_ids))
            .count()
        )

    def purge_provider(self, provider_id: str) -> int:
        """Delete every guide programme of *provider_id* and clear its guide
        timestamps (fetched, start, end, last start), so its editor reads "off".
        For a source whose guide the user switched off. Does not commit."""
        from streamselect.core.database import ProviderDB

        deleted = delete_programmes_chunked(self.session, EpgProgramDB.provider_id == provider_id)
        provider = self.session.query(ProviderDB).filter_by(id=provider_id).first()
        if provider:
            provider.epg_last_fetched = None
            provider.epg_data_start = None
            provider.epg_data_end = None
            provider.epg_last_start = None
        return deleted

    def has_future_programmes(
        self,
        provider_ids: list[str],
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
        after: datetime | None = None,
    ) -> bool:
        """True iff any scoped programme has yet to START (as of *after*).

        The honest test for "this guide still has something to say". It is
        deliberately NOT ``ProviderDB.epg_data_end``, which reads the max
        stop_time and so a single multi-day filler block inflates to a date days
        out while the last real programme started this morning — the exact state
        that made a watchlist look broken rather than out of data. Sibling of
        ``get_programs_starting_soon`` with the same matched-channel and scoping
        rules, reduced to an EXISTS.

        Args:
            provider_ids: Feed-provider IDs whose XMLTV supplies the programmes.
            excluded_channel_provider_ids: Channel-side scoping — drop programmes
                whose matched ChannelDB row belongs to a hidden provider.
            after: The instant to measure "future" from; defaults to now. The
                refresh floor (``EpgManager.needs_refresh``) asks the SAME
                question against ``epg_last_fetched`` — "did the last fetch
                actually produce a start after itself?" — so that guard shares
                this query rather than growing a second one that can drift
                from it.

        Returns:
            True when at least one in-scope programme starts after *after*.
        """
        if not provider_ids:
            return False
        boundary = _now_utc() if after is None else after
        query = self.session.query(EpgProgramDB.id).filter(
            EpgProgramDB.provider_id.in_(provider_ids),
            EpgProgramDB.start_time > boundary,
            EpgProgramDB.channel_db_id.isnot(None),
        )
        query = _scope_programmes(
            query, excluded_provider_ids=excluded_channel_provider_ids
        )
        return query.first() is not None

    def has_stored_programmes(
        self, provider_id: str, *, matched_only: bool = False
    ) -> bool:
        """True iff this provider has any guide row at all.

        Whether a start-time question above can be ANSWERED for this provider.
        With ``matched_only`` it measures the same population
        :meth:`has_future_programmes` does, which is what the refresh floor
        needs: no matched rows means "no starts" carries no information, so the
        floor falls back to the stored ``epg_data_end`` summary instead of
        reading silence as an exhausted guide. A cheap EXISTS on indexed
        columns; the default (any row) is also the first half of
        :meth:`has_unmatched_epg`, which calls this rather than repeating it.

        Args:
            provider_id: The feed provider.
            matched_only: Count only rows linked to a channel
                (``channel_db_id`` not NULL).
        """
        query = self.session.query(EpgProgramDB.id).filter(
            EpgProgramDB.provider_id == provider_id
        )
        if matched_only:
            query = query.filter(EpgProgramDB.channel_db_id.isnot(None))
        return query.first() is not None

    def has_unmatched_epg(self, provider_id: str) -> bool:
        """Return True iff the provider has EPG rows but none are matched to a channel.

        Uses two cheap existence checks on indexed columns — no full-row loading.

        "Unmatched" means the guide was fetched (rows exist) but ``_build_match_map``
        produced no links (all ``channel_db_id`` values are NULL). This happens when
        the fetch ran before the channel list was loaded.  A provider with *no rows at
        all* returns False — that is a "never fetched" state, not an unmatched state;
        ``needs_refresh`` / the never-fetched branch already handles it.
        """
        if not self.has_stored_programmes(provider_id):
            return False  # no rows → not an unmatched guide
        # Any matched row?
        has_matched = (
            self.session.query(EpgProgramDB.id)
            .filter(
                EpgProgramDB.provider_id == provider_id,
                EpgProgramDB.channel_db_id.isnot(None),
            )
            .first()
        )
        return has_matched is None  # rows exist but none are matched

    def has_unmatched_unnamed_epg(self, provider_id: str) -> bool:
        """Return True iff the provider has rows that are BOTH unmatched and unnamed.

        These are *legacy* rows (``channel_db_id`` NULL **and** ``channel_name``
        empty) — stored before per-programme display-name persistence — which the
        DB-only relink cannot fix: tier-1 needs an ``epg_channel_id`` match and
        tiers 2/3 need the display name, which isn't stored. One re-fetch
        repopulates ``channel_name`` and rebuilds the links; afterwards this
        returns False and the cheap relink handles everything. A row that is
        already matched (channel_db_id set) does NOT need re-fetching, so matched
        providers never trigger here even if their legacy rows lack a name.
        """
        from sqlalchemy import or_
        row = (
            self.session.query(EpgProgramDB.id)
            .filter(
                EpgProgramDB.provider_id == provider_id,
                EpgProgramDB.channel_db_id.is_(None),
                or_(
                    EpgProgramDB.channel_name == "",
                    EpgProgramDB.channel_name.is_(None),
                ),
            )
            .first()
        )
        return row is not None
