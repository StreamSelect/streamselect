"""Channels as the app asks about them: what to play, what to diagnose."""

from __future__ import annotations

from streamselect.core.models import MediaType
from streamselect.core.repositories import RepositoryFactory


class ChannelsArea:
    def __init__(self, db) -> None:
        self._db = db

    def playable(self, channel_id: str):
        """The channel's playable DTO, or None."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.get_playable_dto(channel_id)

    def sample_id(self, kind: str):
        """A representative channel id of *kind* (``navigate_to sample:<kind>``), or None."""
        with self._db.session_scope(commit=False) as session:
            return RepositoryFactory(session).channels.get_sample_channel_id(kind)

    def titles_by_id(self, channel_ids) -> dict:
        """``{channel_id: detected_title}`` for *channel_ids* (one chunked read)."""
        ids = list(channel_ids)
        if not ids:
            return {}
        with self._db.session_scope(commit=False) as session:
            return RepositoryFactory(session).channels.detected_titles(ids)

    def series_resume(self, series_id: str, provider_id: str):
        """The episode a series resumes at (smart resume), or None."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).episodes.get_resume_dto(
                series_id=series_id, provider_id=provider_id)

    def diagnostic_target(self, channel_id: str) -> tuple[str, str, str]:
        """``(stream_url, channel_name, episode_label)`` to diagnose; empty when not found.

        A series' own stored URL is synthetic and never streamed, so a series
        gives a representative EPISODE: the last played, else the first.
        """
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            channel = repos.channels.get_by_id(channel_id)
            if not channel:
                return "", "", ""
            name, stream_url, episode_label = channel.name, channel.stream_url, ""
            if channel.media_type == MediaType.SERIES:
                ep = repos.episodes.get_last_played(channel.source_id, channel.provider_id)
                if ep is None:
                    episodes = repos.episodes.get_by_series(channel.source_id, channel.provider_id)
                    ep = episodes[0] if episodes else None
                if ep:
                    stream_url = ep.stream_url
                    episode_label = f"S{ep.season_num:02d}E{ep.episode_num:02d}"
            return stream_url, name, episode_label
