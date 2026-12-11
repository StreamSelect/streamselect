"""Watch progress: what the player records while something plays, and what the
queue-end prompt takes back or keeps.

``media_type`` ``"episode"`` writes the episode store; anything else the channel
store. Completion and the resume point are decided by ``record_watch_progress``
alone. Each method commits its own write.
"""

from __future__ import annotations

from loguru import logger

from streamselect.core.repositories import RepositoryFactory


def _store(repos, media_type: str):
    return repos.episodes if media_type == "episode" else repos.channels


class WatchArea:
    def __init__(self, db) -> None:
        self._db = db

    def record_progress(self, media_type: str, content_id: str, pos_s: float, dur_s: float,
                        threshold: float, played_via: str) -> None:
        """Store a sampled position (promoting to finished past *threshold*)."""
        with self._db.session_scope() as session:
            _store(RepositoryFactory(session), media_type).record_watch_progress(
                content_id, pos_s, dur_s, threshold, played_via)

    def finish_queued(self, media_type: str, content_id: str, threshold: float,
                      played_via: str, *, require_seen: bool) -> bool:
        """Mark an item the playlist moved past as played to the end.

        With *require_seen*, an item with no recorded progress at all was skipped
        by the player (it failed to open), so nothing is written and False is
        returned (QUEUE-1).
        """
        with self._db.session_scope() as session:
            store = _store(RepositoryFactory(session), media_type)
            if require_seen:
                row = store.get_by_id(content_id)
                if (row is not None and int(row.watch_percent or 0) == 0
                        and int(row.watch_progress or 0) == 0 and not row.watch_completed):
                    logger.info("queued item {!r} was skipped by the player "
                                "(never played) — not marked watched", row.title)
                    return False
            # A 100%-complete read, so record_watch_progress sets watch_completed.
            store.record_watch_progress(content_id, 1.0, 1.0, threshold, played_via)
            return True

    def unmark_if_finished(self, episode_id: str) -> bool:
        """Take back a finished mark (and the play) on one episode; False when it
        was not marked finished."""
        with self._db.session_scope() as session:
            episodes = RepositoryFactory(session).episodes
            ep = episodes.get_by_id(episode_id)
            if ep is None or not ep.watch_completed:
                return False
            episodes.mark_watched_bulk([episode_id], False, forget_play=True)
            return True

    def keep_queue_watched(self, episode_ids) -> int:
        """The viewer confirms they watched what the queue marked: it counts as their
        own viewing (``last_played_via = 'manual'``). How many were updated."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).episodes.mark_episodes_as_engaged(list(episode_ids))

    def undo_queue_watched(self, episode_ids) -> tuple[int, int, int]:
        """Take back what the queue itself marked finished; an episode in progress or
        never played keeps its state (QUEUE-1). ``(updated, marked by the queue,
        left alone)``."""
        with self._db.session_scope() as session:
            episodes = RepositoryFactory(session).episodes
            to_clear, skipped = [], 0
            for episode_id in episode_ids:
                ep = episodes.get_by_id(episode_id)
                if ep is not None and ep.watch_completed and ep.last_played_via == "queue":
                    to_clear.append(episode_id)
                else:
                    skipped += 1
            updated = episodes.mark_watched_bulk(to_clear, False, forget_play=True)
            return updated, len(to_clear), skipped
