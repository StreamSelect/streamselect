"""A series as the app opens and plays it: its seasons and episodes, the copies
another source carries, and what each episode play records.

Each method opens its own session and returns plain data (DTOs).
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory
from streamselect.core.series_copies import other_copies


class SeriesArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def tree(self, channel_id: str, series_id: str, provider_id: str) -> tuple[list, list]:
        """``([(SeasonDTO, [EpisodeDTO, …]), …], copies)``. *copies* are the other
        visible copies of the series, looked up only when a season is empty here
        (``[]`` otherwise)."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            seasons = [(s, repos.episodes.get_episodes_dto_by_season(season_id=s.id))
                       for s in repos.seasons.get_seasons_dto(series_id=series_id,
                                                               provider_id=provider_id)]
            copies = []
            if any(not eps for _s, eps in seasons):
                copies = other_copies(session, channel_id,
                                      repos.providers.get_hidden_provider_ids())
            return seasons, copies

    def season_episodes(self, season_id) -> list:
        """The season's episodes as DTOs."""
        return self._read(lambda r: r.episodes.get_episodes_dto_by_season(season_id=season_id))

    def playable_episode(self, episode_id: str):
        """The episode's playable DTO, or None."""
        return self._read(lambda r: r.episodes.get_playable_dto(episode_id))

    def watch_states(self, episode_ids) -> dict:
        """``{episode_id: {field: value}}``: the stored watch state and favourite, the
        fields a tree row repaints from (missing episodes left out)."""
        def read(r):
            out = {}
            for eid in episode_ids:
                row = r.episodes.get_by_id(eid)
                if row is not None:
                    out[eid] = {
                        "is_watched": bool(row.is_watched),
                        "watch_completed": bool(row.watch_completed),
                        "watch_percent": int(row.watch_percent or 0),
                        "watch_progress": int(row.watch_progress or 0),
                        "last_played_via": row.last_played_via,
                        "is_favorite": bool(row.is_favorite),
                    }
            return out
        return self._read(read)

    def mark_watched(self, episode_ids, watched: bool) -> None:
        with self._db.session_scope() as session:
            RepositoryFactory(session).episodes.mark_watched_bulk(list(episode_ids), watched)

    def keep_stream_url(self, episode_id: str, url: str) -> None:
        """Remember the host a failover switched this one episode to."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).episodes.update_stream_url(episode_id, url)

    def record_play(self, episode_id: str, provider_id: str, series_id: str) -> bool:
        """Mark the episode and its series played; False when the series row is gone
        (the episode is still marked)."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            repos.episodes.mark_played(episode_id)
            parent = repos.channels.get_by_source_id(provider_id=provider_id, source_id=series_id)
            if parent is None:
                return False
            repos.channels.mark_played(parent.id)
            return True
