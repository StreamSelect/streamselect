"""The Watch Queue: what the app adds, removes and clears."""

from __future__ import annotations

from streamselect.core.database import ChannelDB, EpisodeDB
from streamselect.core.repositories import RepositoryFactory


def _add(repos, session, channel_id: str) -> None:
    ch = session.get(ChannelDB, channel_id)
    repos.queue.add(channel_id, channel_name=ch.name if ch else "",
                    media_type=ch.media_type if ch else "", source_id=ch.source_id if ch else "")


class QueueArea:
    def __init__(self, db) -> None:
        self._db = db

    def add(self, channel_id: str) -> None:
        self.add_many([channel_id])

    def alert_availability(self, config) -> tuple:
        """``(AlertAvailability, {series_channel_id: (unseen on shown sources, channel
        to open)})`` for Watch Alerts: the same re-validation the Watch Queue's
        Alerts Matched group reads, so the two never differ."""
        from streamselect.core.series_monitor_visibility import (
            resolve_open_channel_id, visible_unseen,
        )
        from streamselect.core.vod_alert_availability import compute_alert_availability

        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            avail = compute_alert_availability(config, repos)
            visibility = {}
            for e in getattr(config, "get_monitored_series", lambda: [])():
                cid = e.get("series_channel_id")
                if not cid:
                    continue
                count, open_key = visible_unseen(e, avail.excluded_provider_ids)
                visibility[cid] = (count, resolve_open_channel_id(repos, open_key, cid)
                                   if count > 0 else cid)
            return avail, visibility

    def section(self, config) -> dict:
        """What the Watch Queue section shows, in one read: ``entries`` (on shown
        sources), ``available_unviewed`` (watch-for matches still on a shown source,
        None when that count failed), ``alerts_matched`` (unviewed matches) and
        ``alerts_matched_series`` (new-episode alerts with something unseen on a
        shown source, each with the channel to open). A failing part is logged and
        left empty; the entries still arrive."""
        from loguru import logger

        from streamselect.core.series_monitor_visibility import (
            resolve_open_channel_id, visible_unseen,
        )
        from streamselect.core.vod_alert_availability import (
            compute_alert_availability, get_unviewed_matched_entries,
        )
        out = {"available_unviewed": None, "alerts_matched": [], "alerts_matched_series": []}
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            hidden = set(repos.providers.get_hidden_provider_ids())
            out["entries"] = repos.queue.get_all(hidden_provider_ids=hidden)
            avail = None
            try:
                avail = compute_alert_availability(config, repos)
                out["available_unviewed"] = avail.unviewed_total
            except Exception:  # silent: the raw config count is the documented fallback
                pass
            try:
                out["alerts_matched"] = get_unviewed_matched_entries(config, repos, avail)
            except Exception:  # noqa: BLE001
                logger.exception("Watch Queue: alerts-matched load failed")
            # ALERT-2: gated to shown sources via `hidden`; see visible_unseen.
            try:
                series = []
                for s in config.get_monitored_series():
                    count, open_key = visible_unseen(s, hidden)
                    if count <= 0:
                        continue
                    entry = dict(s)
                    entry["unseen_new"] = count
                    entry["_open_channel_id"] = resolve_open_channel_id(
                        repos, open_key, s.get("series_channel_id", ""))
                    series.append(entry)
                out["alerts_matched_series"] = series
            except Exception:
                logger.exception("Watch Queue: matched-series gating failed")
        return out

    def add_many(self, channel_ids) -> list:
        """Queue each channel in one transaction (an already queued one is left as
        it is); returns the ids."""
        ids = list(channel_ids)
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            for cid in ids:
                _add(repos, session, cid)
        return ids

    def stranded(self, config=None) -> list:
        """Every channel-grain queue item on an unusable source, in queue order,
        with the copies that could replace it (``queue_replacement.find_stranded``)."""
        from streamselect.data.queue_replacement import SCOPE_ALL, find_stranded

        with self._db.session_scope(commit=False) as session:
            return find_stranded(RepositoryFactory(session), SCOPE_ALL, config)

    def replace_stranded(self, choices, removals=()):
        """Swap each chosen item for its copy and drop the struck ones; the ``Outcome``
        carries the snapshot :meth:`undo_replace` takes."""
        from streamselect.data.queue_replacement import replace

        with self._db.session_scope() as session:
            return replace(session, choices, removals)

    def undo_replace(self, snapshot) -> int:
        """Put back what :meth:`replace_stranded` changed; how many items were restored."""
        from streamselect.data.queue_replacement import undo

        with self._db.session_scope() as session:
            return undo(session, snapshot)

    def remove(self, channel_id: str) -> None:
        with self._db.session_scope() as session:
            RepositoryFactory(session).queue.remove(channel_id)

    def remove_title(self, channel_id: str) -> list[str]:
        """Take every version of the title off the queue; the ids that were on it."""
        from streamselect.data.card_judgments import version_ids
        with self._db.session_scope() as session:
            queue = RepositoryFactory(session).queue
            queued = [cid for cid in version_ids(session, channel_id) if queue.is_queued(cid)]
            for cid in queued:
                queue.remove(cid)
        return queued

    def toggle(self, channel_id: str) -> bool:
        """Queue the channel, or take it off if queued. True when it is now queued."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            if repos.queue.is_queued(channel_id):
                repos.queue.remove(channel_id)
                return False
            _add(repos, session, channel_id)
            return True

    def toggle_episode(self, episode_id: str) -> bool:
        """Queue one episode, or take it off if queued. True when it is now queued.

        The series and episode identity are copied onto the queue row so the entry
        survives an orphaned episode (see WatchQueueDB)."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            if repos.queue.is_episode_queued(episode_id):
                repos.queue.remove_episode(episode_id)
                return False
            ep = session.get(EpisodeDB, episode_id)
            if ep is not None:
                series = repos.channels.get_by_source_id(provider_id=ep.provider_id,
                                                         source_id=ep.series_id)
                repos.queue.add_episode(
                    episode_id,
                    channel_id=series.id if series else ep.series_id,
                    channel_name=(series.name if series else ep.series_name) or "",
                    season_num=ep.season_num, episode_num=ep.episode_num,
                    episode_title=ep.title or "",
                    source_id=series.source_id if series else "")
            return True

    def clear(self) -> None:
        with self._db.session_scope() as session:
            RepositoryFactory(session).queue.clear()

    def clear_watched(self) -> int:
        """Remove finished items; how many went."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).queue.clear_watched()

    def unavailable_count(self) -> int:
        """Entries whose source is hidden (inactive or expired) or whose channel is gone."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            hidden = set(repos.providers.get_hidden_provider_ids())
            return sum(1 for e in repos.queue.get_all(hidden_provider_ids=hidden) if not e.available)

    def clear_unavailable(self) -> None:
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            repos.queue.clear_unavailable(set(repos.providers.get_hidden_provider_ids()))
