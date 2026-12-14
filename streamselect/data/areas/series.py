"""A series as the app opens and plays it: its seasons and episodes, the copies
another source carries, and what each episode play records.

Each method opens its own session and returns plain data (DTOs).
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory
from streamselect.data.series_copies import other_copies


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

    def mirrors(self, channel_id: str, primary_provider_id: str,
                primary_source_id: str) -> list[tuple[str, str]]:
        """Every ``(provider_id, source_id)`` carrying this series now: the entry's
        own source, then its content-key siblings on other sources.

        Both halves are gated on the hidden set (inactive ∪ expired ∪ orphaned).
        The primary used to be added unconditionally, so an expired source kept
        being polled: every pass ran a live fetch per entry, each cycling all of
        its hosts, for a subscription that could serve nothing.

        The pair, not the content key, is the dedupe: one source can list a
        generous content key several times, each its own listing with its own
        episode count, but the same pair must never be checked twice in a pass.
        """
        def read(r):
            hidden = r.providers.get_hidden_provider_ids()
            mirrors: list[tuple[str, str]] = []
            if primary_provider_id not in hidden:
                mirrors.append((primary_provider_id, primary_source_id))
            primary = r.channels.get_by_id(channel_id)
            if not primary or not primary.content_key:
                return mirrors
            seen = {(primary_provider_id, str(primary_source_id))}
            for sib in r.channels.get_content_key_siblings(
                    primary.content_key, channel_id, excluded_provider_ids=hidden):
                if not (sib.get("media_type") == "series" and sib.get("source_id")
                        and sib.get("provider_id")):
                    continue
                pair = (sib["provider_id"], str(sib["source_id"]))
                if pair in seen:
                    continue
                seen.add(pair)
                mirrors.append((sib["provider_id"], sib["source_id"]))
            return mirrors
        return self._read(read)

    def listing_stamps(self, pairs) -> dict:
        """``{(provider_id, source_id): last_modified}`` from each series' catalog row.

        The series list the catalog refresh already fetched stamps every series
        with ``last_modified``, and it moves when an episode is added (owner's
        library 2026-12-13: in all 86 series with stored episodes it sat at or
        after the newest episode, median 0 days). A pair with no stamp is left
        out, which means "unknown": the caller asks the source as before.
        """
        from streamselect.core.database import ChannelDB

        wanted = {(p, str(s)) for p, s in pairs}
        if not wanted:
            return {}
        with self._db.session_scope(commit=False) as session:
            rows = session.query(ChannelDB.provider_id, ChannelDB.source_id, ChannelDB.raw_data).filter(
                ChannelDB.media_type == "series",
                ChannelDB.provider_id.in_({p for p, _ in wanted}),
                ChannelDB.source_id.in_({s for _, s in wanted})).all()
        out = {}
        for provider_id, source_id, raw in rows:
            key = (provider_id, str(source_id))
            stamp = (raw or {}).get("last_modified") if isinstance(raw, dict) else None
            if key in wanted and str(stamp or "").strip().isdigit() and int(stamp) > 0:
                out[key] = int(stamp)
        return out

    def stored_episode_count(self, series_source_id: str, provider_id: str) -> int:
        """Episodes stored for one source's copy of a series (0 before it is opened)."""
        from streamselect.core.database import EpisodeDB, SeasonDB

        with self._db.session_scope(commit=False) as session:
            season_ids = [s for (s,) in session.query(SeasonDB.id).filter(
                SeasonDB.series_id == series_source_id,
                SeasonDB.provider_id == provider_id)]
            if not season_ids:
                return 0
            return session.query(EpisodeDB).filter(EpisodeDB.season_id.in_(season_ids)).count()
