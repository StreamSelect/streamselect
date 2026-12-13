"""Streams that failed and are re-checked until they come back.

Each method opens its own session and returns plain data; the writes take the
background write gate, since every caller is a worker thread.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from loguru import logger

from streamselect.core.repositories.stream_retry import StreamRetryRepository


@dataclass
class StreamRetryEntry:
    """Plain-data snapshot of a retry row: safe to use after the session closes."""
    id: str
    channel_id: str
    channel_name: str
    stream_url: str
    status: str
    attempt_count: int
    last_error: str | None
    next_check_at: datetime | None


def _entries(rows) -> list[StreamRetryEntry]:
    return [
        StreamRetryEntry(
            id=r.id,
            channel_id=r.channel_id,
            channel_name=r.channel_name,
            stream_url=r.stream_url,
            status=r.status,
            attempt_count=r.attempt_count or 0,
            last_error=r.last_error,
            next_check_at=r.next_check_at,
        )
        for r in rows
    ]


class StreamRetryArea:
    def __init__(self, db) -> None:
        self._db = db

    def _write(self, fn) -> None:
        with self._db.session_scope(background=True) as session:
            fn(StreamRetryRepository(session))

    def add_failure(self, channel_id: str, channel_name: str, stream_url: str, error: str) -> None:
        """Record a play failure (upserts the retry row and graduates the ledger)."""
        self._write(lambda repo: repo.add(channel_id, channel_name, stream_url, error))

    def remove(self, entry_id: str) -> None:
        self._write(lambda repo: repo.remove(entry_id))

    def remove_by_channel(self, channel_id: str) -> None:
        self._write(lambda repo: repo.remove_by_channel(channel_id))

    def clear_all(self) -> None:
        self._write(lambda repo: repo.clear_all())

    def pending(self) -> list[StreamRetryEntry]:
        with self._db.session_scope() as session:
            return _entries(StreamRetryRepository(session).get_all_pending())

    def display(self) -> list[StreamRetryEntry]:
        """Pending plus just-recovered rows, for the sidebar."""
        with self._db.session_scope() as session:
            return _entries(StreamRetryRepository(session).get_all_display())

    def check(self, force_all: bool,
              probe: Callable[[str], tuple[bool, "str | None"]],
              on_online: Callable[[StreamRetryEntry], None]) -> bool:
        """Probe the due entries (every pending one when *force_all*) and record
        each verdict. *on_online* hears each stream that came back. True when any
        row changed."""
        with self._db.session_scope(background=True) as session:
            repo = StreamRetryRepository(session)
            rows = repo.get_all_pending() if force_all else repo.get_due()
            changed = False
            for row in rows:
                entry = _entries([row])[0]
                try:
                    ok, err = probe(entry.stream_url)
                    repo.mark_checked(row, ok, err)
                    changed = True
                    if ok:
                        logger.info(f"StreamRetry: {entry.channel_name} is back online")
                        on_online(entry)
                except Exception as exc:
                    logger.warning(f"StreamRetry check error for {entry.channel_name}: {exc}")
                    repo.mark_checked(row, False, str(exc))
                    changed = True
            return changed
