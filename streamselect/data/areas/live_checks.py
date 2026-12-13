"""Whether an airing event's stream carries a picture: which to check next, and
the verdict once checked (the reads and writes behind core/signal_check_manager.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from streamselect.core.database import ChannelDB


class LiveChecksArea:
    def __init__(self, db) -> None:
        self._db = db

    def next_candidate(self, now: datetime, recheck_after: timedelta,
                       live_window: timedelta) -> "dict | None":
        """The oldest-checked event on the air at *now*, or None."""
        cutoff = now - recheck_after
        with self._db.session_scope() as session:
            r = (
                session.query(ChannelDB)
                .filter(
                    ChannelDB.event_start_time.isnot(None),
                    ChannelDB.event_start_time <= now,
                    ChannelDB.event_start_time > now - live_window,
                    (ChannelDB.signal_checked_at.is_(None)
                     | (ChannelDB.signal_checked_at < cutoff)),
                )
                .order_by(ChannelDB.signal_checked_at.asc().nulls_first())
                .first()
            )
            if r is None:
                return None
            return {"id": r.id, "provider_id": r.provider_id, "name": r.name,
                    "url": r.stream_url, "streak": r.signal_dead_streak or 0}

    def record(self, channel_id: str, verdict: str, checked_at: datetime, *,
               live: bool, failed: bool) -> None:
        """Store *verdict*; the dead streak resets on *live*, grows on *failed*,
        and holds for an inconclusive one."""
        with self._db.session_scope(background=True) as session:
            ch = session.get(ChannelDB, channel_id)
            if ch is None:
                return
            ch.signal_verdict = verdict
            ch.signal_checked_at = checked_at
            if live:
                ch.signal_dead_streak = 0
            elif failed:
                ch.signal_dead_streak = (ch.signal_dead_streak or 0) + 1
