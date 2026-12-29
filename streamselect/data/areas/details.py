"""What the details pane shows about one channel, beyond its playable row.

Each method opens its own session and returns plain data (DTOs, strings).
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory
from streamselect.data.areas.base import Area


class DetailsArea(Area):
    def versions(self, channel_id: str, config) -> "list[dict] | None":
        """"Other Versions" rows (``data.details_versions.version_rows``); None when
        the channel is gone."""
        from streamselect.data.details_versions import version_rows
        with self._db.session_scope(commit=False) as session:
            return version_rows(session, channel_id, config)

    def similar(self, channel_id: str, mode: str, tmdb_settings, config) -> list[dict]:
        """"Similar Titles" / "Similar Content" rows (``details_versions.similar_rows``)."""
        from streamselect.data.details_versions import similar_rows
        with self._db.session_scope(commit=False) as session:
            return similar_rows(session, channel_id, mode, tmdb_settings, config)

    def lightbox(self, channel_id: str, config) -> dict:
        """The Similar Titles lightbox's card (``data/lightbox.py``); ``{}`` when gone."""
        from streamselect.data.lightbox import lightbox_card
        with self._db.session_scope(commit=False) as session:
            return lightbox_card(session, channel_id, config)

    def lens_titles(self, lens: str, value: str, anchor_id: str, config, *,
                    limit: int) -> list:
        """``(id, title)`` for the lightbox's facet lens (``data/lightbox.py``)."""
        from streamselect.data.lightbox import lens_titles
        with self._db.session_scope(commit=False) as session:
            return lens_titles(session, lens, value, anchor_id, config, limit=limit)

    def action_state(self, channel_id: str) -> dict:
        """The action bar's stored state for a channel: queue and rating always; its
        own flags and watch state when the channel exists."""
        def read(r):
            state = {"in_queue": r.queue.is_queued(channel_id),
                     "rating": r.ratings.get(channel_id) or 0}
            ch = r.channels.get_by_id(channel_id)
            if ch:
                state.update(
                    is_suppressed=bool(ch.is_rec_suppressed), is_hidden=bool(ch.is_hidden),
                    is_favorite=bool(ch.is_favorite),
                    media_type=str(getattr(ch.media_type, "value", ch.media_type) or ""),
                    watch_progress=int(ch.watch_progress or 0),
                    watch_completed=bool(ch.watch_completed),
                    watch_percent=int(ch.watch_percent or 0))
            return state
        return self._read(read)

    def episode_action_state(self, episode_id: str) -> tuple:
        """``(in_queue, is_favorite, watch_progress, watch_completed, watch_percent)``."""
        def read(r):
            ep = r.episodes.get_by_id(episode_id)
            if ep is None:
                return r.queue.is_episode_queued(episode_id), False, 0, False, 0
            return (r.queue.is_episode_queued(episode_id), bool(ep.is_favorite),
                    int(ep.watch_progress or 0), bool(ep.watch_completed),
                    int(ep.watch_percent or 0))
        return self._read(read)

    def channel_tags(self, channel_id: str) -> list:
        """The channel's tags with their provenance and confidence (DR-0006)."""
        return self._read(lambda r: r.tags.get_channel_tags_dto(channel_id))

    def stream_info(self, channel_id: str):
        """The stored stream measurement, or None."""
        return self._read(lambda r: r.stream_info.get(channel_id))

    def audio_languages(self, content_id: str):
        """A copy's or an episode's audio tracks for the correction window, or None."""
        return self._read(lambda r: r.stream_info.audio_languages(content_id))

    def audio_fixes(self, content_id: str) -> list:
        """The user's audio-language corrections for what a player window is playing."""
        return self._read(lambda r: r.stream_info.audio_fixes().get(content_id, []))

    def correct_audio(self, content_id: str, languages: list, whole_series: bool) -> None:
        """Store the user's language per audio track (None = as the file says)."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).stream_info.correct_audio(content_id, languages, whole_series)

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
