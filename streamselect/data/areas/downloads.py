"""Downloads: the download queue's rows, for ``core/download_manager.py``.

Each method opens its own session and returns plain data. Writes use the
background write gate (``session_scope(background=True)``), as the manager's own
writes did: they are shared between the download worker thread and main-thread
clicks, and the gate's main-thread bypass makes that safe from both.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from streamselect.core.database import ChannelDB, DownloadDB, ProviderDB


@dataclass(frozen=True)
class DownloadRow:
    """One download as stored, with its source's name."""
    id: str
    channel_id: str
    channel_name: str
    provider_id: str
    provider_name: str
    source_url: str
    dest_path: str
    state: str
    paused_by_playback: bool
    total_bytes: int | None
    downloaded_bytes: int
    error: str | None
    updated_at: datetime | None
    history_cleared: bool


def _row(r, names: dict) -> DownloadRow:
    return DownloadRow(
        id=r.id, channel_id=r.channel_id, channel_name=r.channel_name,
        provider_id=r.provider_id, provider_name=names.get(r.provider_id, ""),
        source_url=r.source_url, dest_path=r.dest_path, state=r.state,
        paused_by_playback=bool(r.paused_by_playback), total_bytes=r.total_bytes,
        downloaded_bytes=r.downloaded_bytes or 0, error=r.error,
        updated_at=r.updated_at, history_cleared=bool(r.history_cleared),
    )


def _provider_names(session, provider_ids) -> dict[str, str]:
    if not provider_ids:
        return {}
    return {p.id: p.name for p in session.query(ProviderDB.id, ProviderDB.name)
            .filter(ProviderDB.id.in_(provider_ids)).all()}


class DownloadsArea:
    def __init__(self, db) -> None:
        self._db = db

    # ── reads ──────────────────────────────────────────────────────────────

    def rows(self, states: tuple[str, ...] | None = None) -> list[DownloadRow]:
        """Every download (or those in *states*), queue order."""
        with self._db.session_scope(commit=False) as session:
            q = session.query(DownloadDB)
            if states is not None:
                q = q.filter(DownloadDB.state.in_(states))
            found = q.order_by(DownloadDB.position, DownloadDB.created_at).all()
            names = _provider_names(session, {r.provider_id for r in found})
            return [_row(r, names) for r in found]

    def sources_in_states(self, states: tuple[str, ...]) -> dict[str, str]:
        """``{provider_id: name}`` for every source with a download in *states*."""
        with self._db.session_scope(commit=False) as session:
            ids = {r[0] for r in session.query(DownloadDB.provider_id)
                   .filter(DownloadDB.state.in_(states)).all()}
            names = _provider_names(session, ids)
            return {pid: names.get(pid, pid) for pid in ids}

    # ── writes ─────────────────────────────────────────────────────────────

    def add(self, channel_id: str, provider_id: str, channel_name: str,
            source_url: str, dest_for: Callable) -> str | None:
        """Queue a download at the end; its id, or None when the channel already
        has one that has not failed. ``dest_for(facts)`` gives its path from the
        channel's stored facts (``download_naming.MediaFacts``), read in the
        same transaction; a channel that is gone gives facts from the name."""
        from streamselect.core.download_naming import MediaFacts, facts_from_channel

        with self._db.session_scope(background=True) as session:
            existing = (session.query(DownloadDB)
                        .filter(DownloadDB.channel_id == channel_id)
                        .filter(DownloadDB.state != "failed")
                        .first())
            if existing is not None:
                return None
            channel = session.query(ChannelDB).filter(ChannelDB.id == channel_id).first()
            facts = (facts_from_channel(channel) if channel is not None
                     else MediaFacts(name=channel_name))
            row_id = str(uuid.uuid4())
            session.add(DownloadDB(
                id=row_id, channel_id=channel_id, provider_id=provider_id,
                channel_name=channel_name, source_url=source_url,
                dest_path=str(dest_for(facts)), state="queued",
                position=session.query(DownloadDB).count() or 0,
            ))
            return row_id

    def remove(self, download_id: str) -> str | None:
        """Delete a download; its destination path, or None when it is gone."""
        with self._db.session_scope(background=True) as session:
            row = session.query(DownloadDB).filter_by(id=download_id).first()
            if row is None:
                return None
            dest = row.dest_path
            session.delete(row)
            return dest

    def hide_history(self, states: tuple[str, ...], not_before: datetime | None,
                     not_after: datetime | None, columns: tuple[str, ...]
                     ) -> tuple[int, list[dict]]:
        """Hide rows in *states* not yet hidden whose ``updated_at`` is in
        ``[not_before, not_after)`` (None = unbounded). ``(count, snapshot)``:
        each hidden row's *columns* as a plain dict, for Undo."""
        with self._db.session_scope(background=True) as session:
            query = session.query(DownloadDB).filter(
                DownloadDB.state.in_(states), DownloadDB.history_cleared.is_(False))
            if not_before is not None:
                query = query.filter(DownloadDB.updated_at >= not_before)
            if not_after is not None:
                query = query.filter(DownloadDB.updated_at < not_after)
            found = query.all()
            snapshot = [{col: getattr(r, col) for col in columns} for r in found]
            for r in found:
                r.history_cleared = True
            return len(found), snapshot

    def unhide_history(self, ids) -> int:
        """Show hidden rows again; how many of *ids* still exist."""
        restored = 0
        with self._db.session_scope(background=True) as session:
            for download_id in ids:
                row = session.query(DownloadDB).filter_by(id=download_id).first()
                if row is None:
                    continue
                row.history_cleared = False
                restored += 1
        return restored

    def requeue_paused_by_playback(self, source_free: Callable[[str], bool]) -> None:
        """Queue again every row playback paused whose source ``source_free``."""
        with self._db.session_scope(background=True) as session:
            for row in (session.query(DownloadDB)
                        .filter(DownloadDB.state == "paused")
                        .filter(DownloadDB.paused_by_playback.is_(True)).all()):
                if source_free(row.provider_id):
                    row.state = "queued"
                    row.paused_by_playback = False

    def set_state(self, download_id: str, state: str, *,
                  paused_by_playback: bool | None = None,
                  error: str | None = None) -> bool:
        """Set a row's state (and the pause cause / error when given); False
        when the row is gone."""
        with self._db.session_scope(background=True) as session:
            row = session.query(DownloadDB).filter_by(id=download_id).first()
            if row is None:
                return False
            row.state = state
            if paused_by_playback is not None:
                row.paused_by_playback = paused_by_playback
            if error is not None:
                row.error = error
            return True

    def set_total(self, download_id: str, total: int) -> None:
        with self._db.session_scope(background=True) as session:
            row = session.query(DownloadDB).filter_by(id=download_id).first()
            if row is not None:
                row.total_bytes = total

    def set_downloaded(self, download_id: str, written: int) -> None:
        with self._db.session_scope(background=True) as session:
            row = session.query(DownloadDB).filter_by(id=download_id).first()
            if row is not None:
                row.downloaded_bytes = written
