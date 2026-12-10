"""What the details pane shows about one channel, beyond its playable row.

Each method opens its own session and returns plain data (DTOs, strings).
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory


class DetailsArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def channel_tags(self, channel_id: str) -> list:
        """The channel's tags with their provenance and confidence (DR-0006)."""
        return self._read(lambda r: r.tags.get_channel_tags_dto(channel_id))

    def stream_info(self, channel_id: str):
        """The stored stream measurement, or None."""
        return self._read(lambda r: r.stream_info.get(channel_id))

    def episode_over_series(self, episode_id: str) -> tuple:
        """``(series channel id, episode DTO)`` to show one episode over its series."""
        return self._read(lambda r: (r.stream_info.series_copy_of_episode(episode_id),
                                     r.episodes.get_episode_dto(episode_id)))

    def store_measurement(self, channel_id: str, info: dict, source: str) -> str:
        """Store what a stream contains. A ``played`` reading keeps the bitrate
        history of the previous played one (``merge_bitrate``). Returns *channel_id*."""
        from streamselect.core.stream_info import merge_bitrate

        with self._db.session_scope() as session:
            stream_info = RepositoryFactory(session).stream_info
            if source == "played":
                prev = stream_info.get(channel_id)
                if prev and prev["source"] == "played":
                    info = merge_bitrate(prev["info"], info)
            stream_info.upsert(channel_id, info, source=source)
        return channel_id

    def live_copy(self, channel_id: str, config=None):
        """The live copy to show for *channel_id* (VERS-1), with why it was chosen."""
        from streamselect.core.repositories.channel_live_copy import resolve_live_copy

        return self._read(lambda r: resolve_live_copy(r, channel_id, config=config))

    def provider_urls(self, provider_id: str) -> list[str]:
        """The source's active addresses, in stored order, for playback failover."""
        from streamselect.core.repositories.provider import parse_provider_urls

        def urls(r):
            provider = r.providers.get_by_id(provider_id)
            if not provider or not provider.urls:
                return []
            return [u.get("url") for u in parse_provider_urls(provider.urls)
                    if u.get("is_active", True) and u.get("url")]
        return self._read(urls)

    def provider_detail_target(self, channel_id: str):
        """``(name, media_type, source_id, provider)`` to ask an Xtream source about a
        movie or series, or None when the channel is neither or its source is not Xtream.
        ``provider`` is the plain ``Provider`` model the plugin takes."""
        def target(r):
            ch = r.channels.get_by_id(channel_id)
            if ch is None or ch.media_type not in ("movie", "series"):
                return None
            provider = r.providers.get_by_id(ch.provider_id)
            if provider is None or provider.type != "xtream":
                return None
            return ch.name, ch.media_type, ch.source_id, r.providers.to_model(provider)
        return self._read(target)

    def store_detail_harvest(self, channel_id: str, harvest: dict) -> None:
        """Store what a source said about one title, as the enrichment sweep does."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.apply_metadata_harvest({channel_id: harvest})
