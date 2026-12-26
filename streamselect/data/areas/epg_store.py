"""The guide store: what ``EpgManager`` keeps of each source's XMLTV guide.

Every method opens its own session and returns plain data (``plain_row`` for a
source's settings and a programme). The manager keeps the rules: when to
refresh, which host to fetch from, how to match a guide channel to a stream
(``data/epg_matching.py``, called here with the session it reads through).

Write locking follows the store's measured shape (2026-11-17): the guide store
and the chunked deletes take the background write gate PER WRITE, never for a
whole run (held for a run it blocked every other background writer for 26-57 s
while SQLite was only locked one ~0.2 s batch at a time). Smaller writes take
the gate for their one transaction.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import insert, or_

from streamselect.core import write_gate
from streamselect.core.database import ChannelDB, EpgProgramDB, ProviderDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.repositories.epg import EpgRepository, delete_programmes_chunked
from streamselect.core.repositories.guide_generation import guide_changed
from streamselect.data.plain import PlainRow, plain_row


def _changes_guide(fn):
    """Mark the guide changed before and after *fn*, so an answer read while it
    was writing is not kept as current."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        guide_changed()
        try:
            return fn(*args, **kwargs)
        finally:
            guide_changed()
    return wrapper

#: Programmes per INSERT batch; each batch commits, releasing the write lock.
STORE_BATCH = 2000


class StoredGuide(NamedTuple):
    """What a store run did: *kept* when a partial fetch did not beat the stored
    guide (nothing changed), and the source's programme count after."""
    kept: bool
    count: int


class EpgStoreArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(session)

    # ── sources ───────────────────────────────────────────────────────────

    def active_sources(self) -> tuple[list[PlainRow], set[str]]:
        """``(active sources not hidden, the hidden ids)``. Hidden is the
        canonical inactive or expired set: an expired subscription stays
        active until removed, and nothing its guide holds is usable."""
        def read(session):
            hidden = set(RepositoryFactory(session).providers.get_hidden_provider_ids())
            rows = [plain_row(p) for p in session.query(ProviderDB).filter_by(is_active=True).all()
                    if p.id not in hidden]
            return rows, hidden
        return self._read(read)

    def hidden_channel_ids(self) -> frozenset[str]:
        """Channels the user hid: the matcher leaves them out."""
        from streamselect.data.conditions.user_state import hidden
        return self._read(lambda s: frozenset(
            cid for (cid,) in s.query(ChannelDB.id).filter(hidden(ChannelDB))))

    def source(self, provider_id: str) -> PlainRow | None:
        def read(session):
            row = session.query(ProviderDB).filter_by(id=provider_id).first()
            return plain_row(row) if row is not None else None
        return self._read(read)

    def fetch_target(self, provider_id: str):
        """``(url override, provider model)`` for a fetch: the model (for host
        cycling) only when there is no override. None when the source is gone."""
        def read(session):
            row = session.query(ProviderDB).filter_by(id=provider_id).first()
            if row is None:
                return None
            override = (getattr(row, "epg_url_override", None) or "").strip()
            return override, (None if override
                              else RepositoryFactory(session).providers.to_model(row))
        return self._read(read)

    def mark_unnamed_refetch_attempted(self, provider_id: str) -> None:
        """Persist that the one-time re-fetch for a nameless guide was tried."""
        with self._db.session_scope(background=True) as session:
            row = session.query(ProviderDB).filter_by(id=provider_id).first()
            if row is not None:
                row.epg_unnamed_refetch_attempted = True

    def remember_good_host(self, provider_id: str, base_url: str) -> str | None:
        """Store the host that just served a guide; the source's name when it
        changed, else None."""
        with self._db.session_scope(background=True) as session:
            row = session.query(ProviderDB).filter_by(id=provider_id).first()
            if row is None or getattr(row, "epg_last_good_base_url", None) == base_url:
                return None
            row.epg_last_good_base_url = base_url
            return row.name

    def record_fetch_failure(self, provider_id: str, cause: str, at: datetime) -> None:
        with self._db.session_scope(background=True) as session:
            row = session.query(ProviderDB).filter_by(id=provider_id).first()
            if row is not None:
                row.epg_last_fetch_error = cause
                row.epg_last_fetch_error_at = at

    # ── what the stored guide holds ─────────────────────────────────────────

    def has_stored_programmes(self, provider_id: str, *, matched_only: bool = False) -> bool:
        return self._read(lambda s: EpgRepository(s).has_stored_programmes(
            provider_id, matched_only=matched_only))

    def has_future_programmes(self, provider_ids: list[str],
                              after: datetime | None = None) -> bool:
        return self._read(lambda s: EpgRepository(s).has_future_programmes(
            provider_ids, after=after))

    def has_unmatched_unnamed(self, provider_id: str) -> bool:
        return self._read(lambda s: EpgRepository(s).has_unmatched_unnamed_epg(provider_id))

    def programme_count(self, provider_id: str) -> int:
        return self._read(lambda s: s.query(EpgProgramDB)
                          .filter_by(provider_id=provider_id).count())

    def starting_soon(self, minutes: int, provider_ids: list[str],
                      excluded_channel_provider_ids: set[str]) -> list[PlainRow]:
        """Programmes on *provider_ids*' guides starting within *minutes*, not on
        a channel of an excluded source (``get_programs_starting_soon``)."""
        return self._read(lambda s: [plain_row(p) for p in
                                     EpgRepository(s).get_programs_starting_soon(
                                         minutes, provider_ids,
                                         excluded_channel_provider_ids=excluded_channel_provider_ids)])

    def channel_names(self, channel_ids) -> dict[str, str]:
        ids = {c for c in channel_ids if c}
        if not ids:
            return {}
        return self._read(lambda s: dict(
            s.query(ChannelDB.id, ChannelDB.name).filter(ChannelDB.id.in_(ids)).all()))

    # ── matching ───────────────────────────────────────────────────────────

    def match_map(self, channels, provider_id: str, config) -> dict[str, str]:
        """Guide channel id -> stream channel id (``epg_matching.build_match_map``)."""
        from streamselect.data.epg_matching import build_match_map

        return self._read(lambda s: build_match_map(s, channels, provider_id, config))

    @_changes_guide
    def relink(self, provider_id: str, config) -> int:
        """Re-match a source's stored programmes to streams without fetching:
        the distinct (guide channel, name) pairs go through the matcher as
        guide channels, then only rows whose link changed are updated. The
        number of programme rows updated."""
        import types

        from streamselect.data.epg_matching import build_match_map

        with self._db.session_scope(background=True) as session:
            pairs = (session.query(EpgProgramDB.channel_epg_id, EpgProgramDB.channel_name)
                     .filter(EpgProgramDB.provider_id == provider_id).distinct().all())
            if not pairs:
                return 0
            # All three tiers run: tier 1 keys off epg_id, 2/3 fuzzy-match the
            # display name (the epg_id for legacy rows stored without one).
            channels = [types.SimpleNamespace(epg_id=eid, display_name=(name or eid))
                        for eid, name in pairs]
            updated = 0
            for epg_id, channel_db_id in build_match_map(session, channels, provider_id,
                                                         config).items():
                # IS NULL as well as !=: `col != :val` is never true for NULL.
                updated += (session.query(EpgProgramDB)
                            .filter(EpgProgramDB.provider_id == provider_id,
                                    EpgProgramDB.channel_epg_id == epg_id,
                                    or_(EpgProgramDB.channel_db_id.is_(None),
                                        EpgProgramDB.channel_db_id != channel_db_id))
                            .update({"channel_db_id": channel_db_id},
                                    synchronize_session=False))
            return updated

    @_changes_guide
    def unlink_channel(self, channel_id: str) -> tuple[str | None, int]:
        """Clear a channel's guide link and unlink its programmes;
        ``(its source id or None, programme rows unlinked)``."""
        with self._db.session_scope(background=True) as session:
            channel = session.query(ChannelDB).filter_by(id=channel_id).first()
            provider_id = None
            if channel is not None:
                provider_id = channel.provider_id
                channel.epg_channel_id = None
            updated = (session.query(EpgProgramDB)
                       .filter(EpgProgramDB.channel_db_id == channel_id)
                       .update({"channel_db_id": None}, synchronize_session=False))
            return provider_id, updated

    # ── deletes (chunked, gated per chunk) ─────────────────────────────────

    def purge(self, provider_id: str) -> int:
        """Delete a source's whole guide and clear its guide stamps."""
        with self._db.session_scope() as session:
            return EpgRepository(session).purge_provider(provider_id)

    def prune(self, cutoff: datetime) -> int:
        """Delete programmes on every source that stopped before *cutoff*."""
        with self._db.session_scope() as session:
            return delete_programmes_chunked(session, EpgProgramDB.stop_time < cutoff)

    # ── the store run ──────────────────────────────────────────────────────

    @_changes_guide
    def store_guide(self, provider_id: str, channels, programmes, *, partial: bool,
                    config, now: datetime, honest_end: datetime | None,
                    progress: Callable[[int, int, str], None],
                    on_matched: Callable[[int], None] = lambda _n: None) -> StoredGuide:
        """Replace a source's stored guide with *programmes* and stamp it.

        A *partial* (evicted) fetch only replaces a stored guide it beats;
        otherwise nothing changes (``kept``). ``progress(current, total, message)``
        reports each phase (total -1 while indeterminate); an exception from it
        stops the run, rolling back what is not yet committed.
        """
        from streamselect.data.epg_matching import build_match_map

        total = len(programmes)
        with self._db.session_scope() as session:
            if partial:
                stored = session.query(EpgProgramDB).filter_by(provider_id=provider_id).count()
                if total <= stored:
                    return StoredGuide(kept=True, count=stored)

            progress(0, -1, "Matching channels to your streams…")
            match_map = build_match_map(session, channels, provider_id, config)
            on_matched(len(match_map))
            # Each programme carries its guide channel's display name, so a later
            # relink can fuzzy-match without downloading the guide again.
            names = {ch.epg_id: ch.display_name for ch in channels}

            progress(0, -1, "Clearing old guide…")
            delete_programmes_chunked(session, EpgProgramDB.provider_id == provider_id)

            progress(0, total, f"Saving {total:,} programmes…")
            # Plain rows through a Core INSERT, not ORM objects: 5.4 s instead of
            # 8.8 s for a 288,213-programme guide (measured 2026-11-17).
            batch: list[dict] = []
            min_start: datetime | None = None
            max_start: datetime | None = None    # when the guide runs out
            saved = 0
            report_every = max(1, total // 100)   # ~1% steps
            for prog in programmes:
                batch.append({
                    "provider_id": provider_id,
                    "channel_epg_id": prog.channel_id,
                    "channel_db_id": match_map.get(prog.channel_id),
                    "channel_name": names.get(prog.channel_id, ""),
                    "title": prog.title,
                    "description": prog.description,
                    "start_time": prog.start_time,
                    "stop_time": prog.stop_time,
                    "is_live": prog.is_live,
                    "is_new": prog.is_new,
                })
                if min_start is None or prog.start_time < min_start:
                    min_start = prog.start_time
                if max_start is None or prog.start_time > max_start:
                    max_start = prog.start_time
                if len(batch) >= STORE_BATCH:
                    with write_gate.background_write_gate():
                        session.execute(insert(EpgProgramDB), batch)
                        session.commit()          # release the lock between batches
                    saved += len(batch)
                    batch.clear()
                    if saved % report_every < STORE_BATCH:
                        progress(saved, total,
                                 f"Saving… {saved:,}/{total:,} ({int(saved / total * 100)}%)")
            if batch:
                with write_gate.background_write_gate():
                    session.execute(insert(EpgProgramDB), batch)
                    session.commit()

            source = session.query(ProviderDB).filter_by(id=provider_id).first()
            if source is not None:
                # A partial fetch never stamps epg_last_fetched (so the next tick
                # retries it) and clears no error: the row keeps saying what it
                # said until a whole fetch lands.
                if not partial:
                    source.epg_last_fetched = now
                    source.epg_last_fetch_error = None
                    source.epg_last_fetch_error_at = None
                source.epg_data_start = min_start
                source.epg_data_end = honest_end
                source.epg_last_start = max_start
            with write_gate.background_write_gate():
                session.commit()
            return StoredGuide(kept=False, count=session.query(EpgProgramDB)
                               .filter_by(provider_id=provider_id).count())
