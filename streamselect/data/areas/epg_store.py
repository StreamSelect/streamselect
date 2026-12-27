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

from sqlalchemy import insert, literal, select

from streamselect.core import write_gate
from streamselect.core.database import ChannelDB, EpgProgramDB, ProviderDB
from streamselect.core.guide_copies import GuideCopyDB, once_each
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.repositories.epg import (
    EpgRepository, delete_programmes_chunked, swap_programmes)
from streamselect.core.repositories.guide_generation import guide_changed
from streamselect.data.areas.base import Area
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

#: Programmes per batch, reached at a channel's end; each batch commits, releasing the
#: write lock.
STORE_BATCH = 2000
#: Guide channels re-matched per write.
RELINK_BATCH = 50


def _stored(session, provider_id: str) -> int:
    """How many programmes a source's guide has, each once however many copies list it."""
    return session.query(EpgProgramDB).filter(
        EpgProgramDB.provider_id == provider_id, once_each(EpgProgramDB.channel_db_id)).count()


def _guide_channel(provider_id: str, epg_id: str) -> tuple:
    """The conditions for one guide channel's programmes. The source is spelled so that no
    index serves it: SQLite would read its whole guide, not the channel's 70 rows."""
    return EpgProgramDB.channel_epg_id == epg_id, EpgProgramDB.provider_id.op("||")("") == provider_id


class StoredGuide(NamedTuple):
    """What a store run did: *kept* when a partial fetch did not beat the stored
    guide (nothing changed), and the source's programme count after."""
    kept: bool
    count: int


class EpgStoreArea(Area):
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
        return self._read_session(read)

    def hidden_channel_ids(self) -> frozenset[str]:
        """Channels the user hid: the matcher leaves them out."""
        from streamselect.data.conditions.user_state import hidden
        return self._read_session(lambda s: frozenset(
            cid for (cid,) in s.query(ChannelDB.id).filter(hidden(ChannelDB))))

    def source(self, provider_id: str) -> PlainRow | None:
        def read(session):
            row = session.get(ProviderDB, provider_id)
            return plain_row(row) if row is not None else None
        return self._read_session(read)

    def fetch_target(self, provider_id: str):
        """``(url override, provider model)`` for a fetch: the model (for host
        cycling) only when there is no override. None when the source is gone."""
        def read(session):
            row = session.get(ProviderDB, provider_id)
            if row is None:
                return None
            override = (getattr(row, "epg_url_override", None) or "").strip()
            return override, (None if override
                              else RepositoryFactory(session).providers.to_model(row))
        return self._read_session(read)

    def mark_unnamed_refetch_attempted(self, provider_id: str) -> None:
        """Persist that the one-time re-fetch for a nameless guide was tried."""
        with self._db.session_scope(background=True) as session:
            row = session.get(ProviderDB, provider_id)
            if row is not None:
                row.epg_unnamed_refetch_attempted = True

    def remember_good_host(self, provider_id: str, base_url: str) -> str | None:
        """Store the host that just served a guide; the source's name when it
        changed, else None."""
        with self._db.session_scope(background=True) as session:
            row = session.get(ProviderDB, provider_id)
            if row is None or getattr(row, "epg_last_good_base_url", None) == base_url:
                return None
            row.epg_last_good_base_url = base_url
            return row.name

    def record_fetch_failure(self, provider_id: str, cause: str, at: datetime) -> None:
        with self._db.session_scope(background=True) as session:
            row = session.get(ProviderDB, provider_id)
            if row is not None:
                row.epg_last_fetch_error = cause
                row.epg_last_fetch_error_at = at

    # ── what the stored guide holds ─────────────────────────────────────────

    def has_stored_programmes(self, provider_id: str, *, matched_only: bool = False) -> bool:
        return self._read_session(lambda s: EpgRepository(s).has_stored_programmes(
            provider_id, matched_only=matched_only))

    def has_future_programmes(self, provider_ids: list[str],
                              after: datetime | None = None) -> bool:
        return self._read_session(lambda s: EpgRepository(s).has_future_programmes(
            provider_ids, after=after))

    def has_unmatched_unnamed(self, provider_id: str) -> bool:
        return self._read_session(lambda s: EpgRepository(s).has_unmatched_unnamed_epg(provider_id))

    def programme_count(self, provider_id: str) -> int:
        return self._read_session(lambda s: _stored(s, provider_id))

    def starting_soon(self, minutes: int, provider_ids: list[str],
                      excluded_channel_provider_ids: set[str]) -> list[PlainRow]:
        """Programmes on *provider_ids*' guides starting within *minutes*, not on
        a channel of an excluded source (``get_programs_starting_soon``)."""
        return self._read_session(lambda s: [plain_row(p) for p in
                                     EpgRepository(s).get_programs_starting_soon(
                                         minutes, provider_ids,
                                         excluded_channel_provider_ids=excluded_channel_provider_ids)])

    def channel_names(self, channel_ids) -> dict[str, str]:
        ids = {c for c in channel_ids if c}
        if not ids:
            return {}
        return self._read_session(lambda s: dict(
            s.query(ChannelDB.id, ChannelDB.name).filter(ChannelDB.id.in_(ids)).all()))

    # ── matching ───────────────────────────────────────────────────────────

    def match_map(self, channels, provider_id: str, config) -> dict[str, str]:
        """Guide channel id -> stream channel id (``epg_matching.build_match_map``)."""
        from streamselect.data.epg_matching import build_match_map

        return self._read_session(lambda s: build_match_map(s, channels, provider_id, config))

    @_changes_guide
    def relink(self, provider_id: str, config) -> int:
        """Re-match a source's stored programmes to streams without fetching: the
        distinct (guide channel, name) pairs go through the matcher as guide channels,
        then only guide channels listed on the wrong streams are written, a few at a
        time. The number of programme rows changed."""
        import types

        from streamselect.data.epg_matching import guide_links

        with self._db.session_scope() as session:
            listed: dict[str, set] = {}
            names: dict[str, str] = {}
            for epg_id, name, stream in (
                    session.query(EpgProgramDB.channel_epg_id, EpgProgramDB.channel_name, EpgProgramDB.channel_db_id)
                    .filter(EpgProgramDB.provider_id == provider_id).distinct()):
                listed.setdefault(epg_id, set()).add(stream)
                names[epg_id] = name or names.get(epg_id, "")
            if not listed:
                return 0
            # All three tiers run: tier 1 keys off epg_id, 2/3 fuzzy-match the
            # display name (the epg_id for legacy rows stored without one).
            links = guide_links(session, [types.SimpleNamespace(epg_id=eid, display_name=names[eid] or eid)
                                          for eid in listed], provider_id, config)
            wrong = [eid for eid, streams in listed.items() if links.of(eid) and streams != set(links.of(eid))]
            changed = 0
            for start in range(0, len(wrong), RELINK_BATCH):
                with write_gate.background_write_gate():
                    changed += sum(self._list_on(session, provider_id, eid, listed[eid], links.of(eid))
                                   for eid in wrong[start:start + RELINK_BATCH])
                    session.commit()
            return changed + self._keep_copies(session, provider_id, links, names)

    @staticmethod
    def _list_on(session, provider_id: str, epg_id: str, have: set, want: dict) -> int:
        """Put one guide channel's programmes on exactly the streams *want*, from the ones
        it is on (*have*; None = unmatched). The rows changed."""
        def on(stream):
            query = session.query(EpgProgramDB).filter(*_guide_channel(provider_id, epg_id))
            return query.filter(EpgProgramDB.channel_db_id.is_(None) if stream is None
                                else EpgProgramDB.channel_db_id == stream)
        gone, changed = sorted(have - set(want), key=lambda c: c or ""), 0
        kept = [c for c in want if c in have]
        if not kept or None in gone:                # rows nobody lists move over rather than go
            moved = gone.pop(0)
            kept = kept or [next(iter(want))]
            changed += on(moved).update({"channel_db_id": kept[0]}, synchronize_session=False)
        for stream in gone:
            changed += on(stream).delete(synchronize_session=False)
        fields = [c for c in EpgProgramDB.__table__.columns if c.name not in ("id", "channel_db_id")]
        for stream in (c for c in want if c not in have and c != kept[0]):
            changed += session.execute(insert(EpgProgramDB).from_select(
                [*(c.name for c in fields), "channel_db_id"],
                select(*fields, literal(stream)).where(
                    *_guide_channel(provider_id, epg_id), EpgProgramDB.channel_db_id == kept[0]))).rowcount
        return changed

    @staticmethod
    def _keep_copies(session, provider_id: str, links, names: dict[str, str]) -> int:
        """Store which channels are copies, when that differs from what is stored: 1, else 0."""
        now = {cid: (names.get(epg_id) or epg_id, doubt)
               for epg_id, found in links.copies.items() for cid, doubt in found.items()}
        mine = session.query(GuideCopyDB).filter(GuideCopyDB.provider_id == provider_id)
        if {c.channel_id: (c.listed_as, c.unsure) for c in mine} == now:
            return 0
        with write_gate.background_write_gate():
            mine.delete(synchronize_session=False)
            if now:
                session.execute(insert(GuideCopyDB), [
                    {"provider_id": provider_id, "channel_id": cid, "listed_as": name, "unsure": doubt}
                    for cid, (name, doubt) in now.items()])
            session.commit()
        return 1

    @_changes_guide
    def unlink_channel(self, channel_id: str) -> tuple[str | None, int]:
        """Clear a channel's guide link and unlink its programmes;
        ``(its source id or None, programme rows unlinked)``. A copy's are deleted: the
        channel it copies has the same ones."""
        with self._db.session_scope(background=True) as session:
            channel = session.get(ChannelDB, channel_id)
            provider_id = None
            if channel is not None:
                provider_id = channel.provider_id
                channel.epg_channel_id = None
            mine = session.query(EpgProgramDB).filter(EpgProgramDB.channel_db_id == channel_id)
            copy = session.query(GuideCopyDB).filter(GuideCopyDB.channel_id == channel_id)
            if copy.delete(synchronize_session=False):
                return provider_id, mine.delete(synchronize_session=False)
            return provider_id, mine.update({"channel_db_id": None}, synchronize_session=False)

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

    @staticmethod
    def _stored_ids(session, provider_id: str, new) -> tuple[dict, dict]:
        """``(programme ids by guide channel, guide channels by stream)`` for a source's
        stored guide. The second holds only channels missing from *new*: when a guide
        renames a channel, its old programmes go as the stream's new ones arrive."""
        ids: dict[str, list[int]] = {}
        renamed: dict[str, set[str]] = {}
        for row_id, epg_id, stream in session.query(
                EpgProgramDB.id, EpgProgramDB.channel_epg_id, EpgProgramDB.channel_db_id
                ).filter(EpgProgramDB.provider_id == provider_id):
            ids.setdefault(epg_id, []).append(row_id)
            if stream and epg_id not in new:
                renamed.setdefault(stream, set()).add(epg_id)
        return ids, renamed

    @_changes_guide
    def store_guide(self, provider_id: str, channels, programmes, *, partial: bool,
                    config, now: datetime, honest_end: datetime | None,
                    progress: Callable[[int, int, str], None],
                    on_matched: Callable[[int], None] = lambda _n: None) -> StoredGuide:
        """Replace a source's stored guide with *programmes* and stamp it.

        A few channels at a time, each batch taking the old programmes out and putting
        the new ones in with one write: a channel has its old schedule or its new one
        at every moment, and still does if the run stops part-way. The stamps come last,
        so a run that stopped is fetched again.

        A *partial* (evicted) fetch only replaces a stored guide it beats;
        otherwise nothing changes (``kept``). ``progress(current, total, message)``
        reports each phase (total -1 while indeterminate); an exception from it
        stops the run, rolling back what is not yet committed.
        """
        from streamselect.data.epg_matching import guide_links

        total = len(programmes)
        with self._db.session_scope() as session:
            if partial:
                stored = _stored(session, provider_id)
                if total <= stored:
                    return StoredGuide(kept=True, count=stored)

            progress(0, -1, "Matching channels to your streams…")
            links = guide_links(session, channels, provider_id, config)
            on_matched(len(links.main))
            # Each programme carries its guide channel's display name, so a later
            # relink can fuzzy-match without downloading the guide again.
            names = {ch.epg_id: ch.display_name for ch in channels}

            progress(0, total, f"Saving {total:,} programmes…")
            new: dict[str, list] = {}
            for prog in programmes:
                new.setdefault(prog.channel_id, []).append(prog)
            old, replaced_by = self._stored_ids(session, provider_id, new)
            rows: list[dict] = []
            old_ids: list[int] = []
            saved = waiting = 0
            report_every = max(1, total // 100)   # ~1% steps
            for epg_id, progs in new.items():
                streams = list(links.of(epg_id)) or [None]
                waiting += len(progs)
                rows += [{
                    "provider_id": provider_id,
                    "channel_epg_id": epg_id,
                    "channel_db_id": stream,
                    "channel_name": names.get(epg_id, ""),
                    "title": prog.title,
                    "description": prog.description,
                    "start_time": prog.start_time,
                    "stop_time": prog.stop_time,
                    "is_live": prog.is_live,
                    "is_new": prog.is_new,
                } for stream in streams for prog in progs]
                for replaced in (epg_id, *(e for stream in streams for e in replaced_by.pop(stream, ()))):
                    old_ids += old.pop(replaced, ())
                if len(rows) >= STORE_BATCH or len(old_ids) >= STORE_BATCH:
                    swap_programmes(session, old_ids, rows)
                    before, saved = saved, saved + waiting
                    rows, old_ids, waiting = [], [], 0
                    if saved // report_every > before // report_every:
                        progress(saved, total,
                                 f"Saving… {saved:,}/{total:,} ({int(saved / total * 100)}%)")
            swap_programmes(session, old_ids, rows)
            # What is left is on channels the new guide no longer lists.
            swap_programmes(session, [i for ids in old.values() for i in ids], [])
            self._keep_copies(session, provider_id, links, names)
            starts = [prog.start_time for prog in programmes]
            min_start = min(starts, default=None)
            max_start = max(starts, default=None)    # when the guide runs out

            source = session.get(ProviderDB, provider_id)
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
            return StoredGuide(kept=False, count=_stored(session, provider_id))
