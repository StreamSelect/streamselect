"""What each play did: the attempt's verdict, then how long it ran.

Rows feed a source's Analytics tab (``AnalyticsArea.playback``). Each method
commits its own write.
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory


class PlaybackArea:
    def __init__(self, db) -> None:
        self._db = db

    def record_play(self, **fields) -> int:
        """Store one attempt's verdict (``PlaybackEventRepository.record`` fields); its id."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).playback_events.record(**fields)

    def update_play(self, event_id: int, **fields) -> None:
        """Amend an attempt: its outcome, time to picture or seconds watched."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).playback_events.update(event_id, **fields)
