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

    def series_alert_fields(self, channel_ids) -> dict:
        """``{channel_id: {source_id, provider_id, title, display_title, region,
        language, source}}`` for the series a new-episode alert names: plain strings,
        stored at ingestion (never parsed here); missing channels left out."""
        out: dict[str, dict] = {}
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            for cid in channel_ids:
                ch = repos.channels.get_by_id(cid)
                if ch is None:
                    continue
                provider = repos.providers.get_by_id(ch.provider_id) if ch.provider_id else None
                out[cid] = {
                    "source_id": ch.source_id or "",
                    "provider_id": ch.provider_id or "",
                    "title": ch.name or "",
                    "display_title": ch.detected_title or ch.name or "",
                    "region": ch.detected_region or "",
                    "language": ch.detected_prefix or "",
                    "source": (provider.name if provider else "") or "",
                }
        return out

    def menu_basics(self, channel_id: str) -> "dict | None":
        """The few fields a guide row's channel menu shows (media type, favourite,
        queued, rating, hidden, name), or None when the channel is gone."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            ch = repos.channels.get_by_id(channel_id)
            if ch is None:
                return None
            return {"media_type": ch.media_type or "", "is_favorite": bool(ch.is_favorite),
                    "in_queue": repos.queue.is_queued(channel_id),
                    "rating": repos.ratings.get(channel_id) or 0,
                    "is_hidden": bool(ch.is_hidden), "channel_name": ch.name or ""}

    def menu_fields(self, channel_id: str) -> "dict | None":
        """What a channel's right-click menu shows from the library, or None when the
        channel is gone: its state, queue and rating, its other versions (hidden
        sources left out, the details pane's "Other Versions" lookup) and the
        collections it or a version sits in. Plain values, keyed as the menu names them."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            channel = repos.channels.get_by_id(channel_id)
            if channel is None:
                return None
            content_key = channel.content_key or ""
            versions: list = []
            if content_key:
                versions = repos.channels.get_content_key_siblings(
                    content_key, channel_id,
                    excluded_provider_ids=repos.providers.get_hidden_provider_ids())
            return {
                "media_type": channel.media_type or "",
                "is_favorite": bool(channel.is_favorite),
                "in_queue": repos.queue.is_queued(channel_id),
                "rating": repos.ratings.get(channel_id) or 0,
                "is_hidden": bool(channel.is_hidden),
                "is_vod_watched": bool(channel.watch_completed),
                "channel_name": channel.name or "",
                # Stored at ingestion, never parsed here.
                "detected_title": channel.detected_title or "",
                "user_category": channel.user_category,
                "watch_progress": int(channel.watch_progress or 0),
                "watch_completed": bool(channel.watch_completed),
                "content_key": content_key,
                "variant_count": len(versions) + 1,
                "variant_options": versions,
                "collections": repos.tags.collection_choices_for(
                    [channel_id, *(v["id"] for v in versions)]),
            }

    def media_type(self, channel_id: str):
        """The channel's media type (``live`` / ``movie`` / ``series``), or None."""
        with self._db.session_scope(commit=False) as session:
            ch = RepositoryFactory(session).channels.get_by_id(channel_id)
            return ch.media_type if ch is not None else None

    def copies_elsewhere(self, channel_id: str) -> list[dict]:
        """Every other copy of the title (same stored ``content_key``), inactive sources
        included, ranked as the details pane's "Other Versions" ranks them."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            ch = repos.channels.get_by_id(channel_id)
            if ch is None or not ch.content_key:
                return []
            return repos.channels.get_content_key_siblings(ch.content_key, channel_id)

    def keep_stream_url(self, channel_id: str, url: str) -> None:
        """Remember the host a failover switched this one channel to."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.update_stream_url(channel_id, url)

    def live_events(self) -> list:
        """Live event channels on shown sources, as ``LiveEventDTO``s."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            return repos.channels.get_live_events_dto(
                excluded_provider_ids=set(repos.providers.get_hidden_provider_ids()))

    def available_ids(self, channel_ids) -> set:
        """The ids still on a shown source and not hidden by the user."""
        ids = set(channel_ids)
        if not ids:
            return set()
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            excluded = set(repos.providers.get_hidden_provider_ids())
            return repos.channels.filter_available_ids(ids, excluded)

    def primary_genre(self, channel_id: str):
        """The title's main genre (from its tags), or None."""
        with self._db.session_scope(commit=False) as session:
            return RepositoryFactory(session).channels.get_primary_genre(channel_id)

    def source_category(self, channel_id: str):
        """The category the source files the channel under, or None."""
        with self._db.session_scope(commit=False) as session:
            ch = RepositoryFactory(session).channels.get_by_id(channel_id)
            return (ch.category or None) if ch is not None else None

    def names_by_id(self, channel_ids) -> dict:
        """``{channel_id: raw name}`` for the channels that still exist."""
        from streamselect.core.database import ChannelDB
        from streamselect.core.sql_batching import fetch_in_chunks

        ids = list(dict.fromkeys(channel_ids))
        with self._db.session_scope(commit=False) as session:
            return dict(fetch_in_chunks(
                lambda chunk: session.query(ChannelDB.id, ChannelDB.name)
                .filter(ChannelDB.id.in_(chunk)).all(), ids))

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
