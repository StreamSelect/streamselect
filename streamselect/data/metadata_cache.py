"""The stored metadata cache: reading a channel's cached details, judging them
stale, and writing a fetch back without blanking what was known.

A mixin for ``MetadataManager`` (``core/metadata_manager.py``), which owns the
provider chain and the network; these methods are the database half of it.
Each opens and closes its own session, never across a network call.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Tuple

from loguru import logger

from streamselect.core.database import ChannelDB, MetadataDB
from streamselect.metadata_providers.base import MetadataResult


class MetadataCacheMixin:
    """The cache half of ``MetadataManager``; needs ``self.db``, ``_derive_year``
    and the two TTL constants from the class it is mixed into."""

    def _load_channel_for_metadata(
        self, channel_id: str, force_refresh: bool
    ) -> Optional[Tuple[Optional[MetadataResult], Optional[MetadataResult], str, str]]:
        """Read-only lookup: channel name/media_type + cached metadata, own short scope.

        Runs in its own ``session_scope(commit=False)`` that closes before
        this method returns — the caller (``get_metadata``) performs any
        network fetch strictly AFTER this session is gone, never inside it.

        Args:
            channel_id: Channel ID to look up.
            force_refresh: If True, skip the cache check (still reads identity).

        Returns:
            ``None`` when the channel doesn't exist. Otherwise
            ``(fresh_or_None, stale_or_None, channel_name, media_type)``.

            A non-None FIRST element means the cache was fresh and the caller
            should return it directly without any network fetch. A non-None
            SECOND element means there is stored metadata that has aged past
            its TTL: the caller refetches, but keeps this to fall back on and
            to fill whatever the refetch fails to return. Losing that was the
            bug — a stale row was simply discarded, so a refetch that returned
            less than we already knew showed the user nothing.
        """
        with self.db.session_scope(commit=False) as session:
            logger.debug(f"Querying for channel {channel_id}...")
            channel = session.query(ChannelDB).filter_by(id=channel_id).first()

            if not channel:
                logger.warning(f"Channel not found: {channel_id}")
                return None

            logger.debug(f"Found channel: {channel.name}")
            ch_name = channel.name
            ch_media_type = channel.media_type

            cached_result = None
            stale_result = None
            if channel.metadata_id:
                cached = self._get_cached_metadata(session, channel.metadata_id)
                if cached:
                    stored = self._metadata_db_to_result(cached, session, channel.id)
                    if force_refresh or self._is_stale(cached):
                        stale_result = stored
                    else:
                        cached_result = stored

            return (cached_result, stale_result, ch_name, ch_media_type)

    def _persist_metadata_cache(
        self, channel_id: str, result: MetadataResult,
        providers_tried: List[str], ch_name: str,
    ) -> Optional[MetadataResult]:
        """Write phase: open a fresh session only AFTER all network I/O is done.

        Re-queries the channel in this new session (the one from
        ``_load_channel_for_metadata`` is long closed) — a channel deleted
        between the read and this write is logged and skipped rather than
        raising.

        Args:
            channel_id: Channel ID to persist metadata for.
            result: The merged provider result to cache.
            providers_tried: Provider names that contributed data (for logging).
            ch_name: Channel display name (for logging only).

        Returns:
            The row as it stands AFTER the write, mapped to a ``MetadataResult``
            inside the session (ORM objects must not outlive it — the project rules),
            or ``None`` if the channel vanished. The caller returns this rather
            than its own ``result`` because the write preserves fields the
            refetch did not supply.
        """
        with self.db.session_scope(background=True) as session:
            channel = session.query(ChannelDB).filter_by(id=channel_id).first()
            if not channel:
                logger.warning(
                    f"Channel disappeared before metadata cache write: {channel_id}"
                )
                return None
            self._save_metadata_cache(session, channel, result)
            stored_row = self._get_cached_metadata(session, channel.metadata_id)
            stored = (self._metadata_db_to_result(stored_row, session, channel.id)
                      if stored_row else None)
        logger.info(f"Cached metadata for {ch_name} from: {', '.join(providers_tried)}")
        return stored
    
    def _get_cached_metadata(self, session, metadata_id: str) -> Optional[MetadataDB]:
        """Get cached metadata from database"""
        return session.query(MetadataDB).filter_by(id=metadata_id).first()
    
    def _is_stale(self, metadata: MetadataDB) -> bool:
        """Check if cached metadata is stale
        
        Args:
            metadata: MetadataDB instance
        
        Returns:
            True if metadata should be refreshed
        """
        if not metadata.fetched_at:
            return True
        
        # Use different TTL for old vs new content
        now = datetime.now()
        age_days = (now - metadata.fetched_at).days
        
        # Check if content is old (released > 2 years ago)
        is_old_content = False
        if metadata.year:
            current_year = now.year
            is_old_content = (current_year - metadata.year) > 2
        
        ttl_days = self.OLD_CONTENT_CACHE_TTL_DAYS if is_old_content else self.DEFAULT_CACHE_TTL_DAYS
        
        return age_days > ttl_days
    
    @staticmethod
    def _channel_facts(session, channel_id):
        """The title's first year, rating and TMDb id, stored on the channel (their one home)."""
        if session is None or not channel_id:
            return (None, None, None)
        from streamselect.core.database import ChannelDB
        return session.query(ChannelDB.detected_release_year, ChannelDB.detected_rating,
                             ChannelDB.detected_tmdb_id).filter(
            ChannelDB.id == channel_id).first() or (None, None, None)

    def _metadata_db_to_result(self, metadata: MetadataDB, session=None,
                               channel_id: "str | None" = None) -> MetadataResult:
        """Convert MetadataDB to MetadataResult. Cast and directors come from
        ``core.credits`` (the one reader of credits) and genres from
        ``core.genres`` (the one reader of genre) when the channel is known."""
        from streamselect.data.genres import genres_of
        facts = self._channel_facts(session, channel_id)
        cast, director = metadata.cast or [], metadata.director
        if session is not None and channel_id:
            from streamselect.data.credits import credits_for
            found = credits_for(session, [channel_id]).get(channel_id)
            if found is not None:
                cast = [{"name": n, "character": c, "photo_url": None} for n, c in found.cast]
                director = ", ".join(found.directors) or None
        return MetadataResult(
            title=metadata.title,
            year=(facts[0] or self._derive_year(metadata.year, metadata.release_date)),   # its FIRST year
            plot=metadata.plot,
            tagline=metadata.tagline,
            original_language=metadata.original_language,
            alt_titles=metadata.alt_titles or [],

            poster_url=metadata.poster_url,
            backdrop_url=metadata.backdrop_url,

            cast=cast,
            crew=metadata.crew or [],
            director=director,

            genres=list(genres_of(session, channel_id)) if session is not None and channel_id else [],
            content_rating=metadata.content_rating,

            rating=facts[1],
            rating_count=metadata.rating_count,

            runtime=metadata.runtime,
            release_date=metadata.release_date,

            trailer_url=metadata.trailer_url,
            imdb_id=metadata.imdb_id,
            tmdb_id=facts[2],

            provider_name=metadata.source,
            confidence=1.0
        )
    
    @staticmethod
    def _fill_if_present(metadata: MetadataDB, field: str, value) -> None:
        """Write *value* onto *metadata.field* only when it carries information.

        "Carries information" means not ``None`` and not an empty
        string/list — an empty list from a provider that returned no cast is
        the same statement as "I don't know", and it must not overwrite a cast
        we already have. ``0`` and ``False`` are kept: a rating of 0 or a
        runtime of 0 is a real answer, so the test is explicitly against
        ``None``/empty-container rather than plain falsiness.
        """
        if value is None:
            return
        if isinstance(value, (str, list, tuple, dict)) and len(value) == 0:
            return
        setattr(metadata, field, value)

    def _save_metadata_cache(self, session, channel: ChannelDB, result: MetadataResult):
        """Save metadata result to cache"""
        try:
            logger.debug(f"Saving metadata cache for {channel.name}")
            
            # Create or update MetadataDB entry
            if channel.metadata_id:
                metadata = session.query(MetadataDB).filter_by(id=channel.metadata_id).first()
            else:
                metadata = None
            
            if not metadata:
                # Generate new ID
                metadata_id = f"meta_{channel.id}"
                metadata = MetadataDB(id=metadata_id)
                session.add(metadata)
                channel.metadata_id = metadata_id
            
            # Update fields — FILLING IN, never blanking out.
            #
            # Every assignment here used to be unconditional, which turned a
            # thin refetch into DATA LOSS. The path: a cached row ages past its
            # TTL (30 days, 90 for old content), so the next time its details
            # pane opens, ``get_metadata`` skips the cache and re-runs the
            # provider chain. If that chain now returns less than it did the
            # first time — a provider disabled, an API key removed, a title the
            # provider no longer matches, a rate limit — the result still has
            # *something* (a title is enough to pass the save gate), and every
            # field it lacks was written back as ``None`` OVER a perfectly good
            # stored value. The user watched a poster that was visible in the
            # results row report "No poster available" in the details pane
            # (user report), and the row would have followed on the
            # next reload.
            #
            # A refetch that learns less than we already knew is not new
            # information, so it does not get to erase old information. Fresh
            # values always win; absent ones leave what is there alone. A
            # deliberate wipe belongs in an explicit "clear metadata" action,
            # not as a silent side effect of opening a details pane.
            _keep = self._fill_if_present

            _keep(metadata, "title", result.title)
            _keep(metadata, "year", self._derive_year(result.year, result.release_date))
            _keep(metadata, "plot", result.plot)
            _keep(metadata, "tagline", result.tagline)
            _keep(metadata, "original_language", result.original_language)

            _keep(metadata, "poster_url", result.poster_url)
            _keep(metadata, "backdrop_url", result.backdrop_url)

            _keep(metadata, "crew", result.crew)

            _keep(metadata, "content_rating", result.content_rating)

            _keep(metadata, "rating_count", result.rating_count)

            _keep(metadata, "runtime", result.runtime)
            _keep(metadata, "release_date", result.release_date)

            _keep(metadata, "trailer_url", result.trailer_url)
            _keep(metadata, "imdb_id", result.imdb_id)

            # Provenance and freshness are always overwritten: they describe THIS
            # fetch, not the content. Stamping fetched_at is what stops the row
            # from being re-fetched on every single selection once it goes stale.
            metadata.source = result.provider_name
            metadata.fetched_at = datetime.now()
            
            # Credits live ONLY as tags (core.credits reads them). A merge, never
            # a replace, so a thinner fetch never erases a known credit.
            from streamselect.core.repositories.tag import TagRepository
            from streamselect.core.tag_decomposer import credit_tags, metadata_genre_tags
            # The channel holds the title's one rating and TMDb id; the details'
            # values fill them only when the list gave none.
            from streamselect.core.content_identity import content_key_for, valid_tmdb_id
            if channel.detected_rating is None and result.rating:
                channel.detected_rating = result.rating
            if not channel.detected_tmdb_id and valid_tmdb_id(result.tmdb_id):
                channel.detected_tmdb_id = valid_tmdb_id(result.tmdb_id)
                channel.content_key = content_key_for(channel)   # the id changes the title's key
            # The title's one year can now use the details' year (content_identity.title_year).
            from streamselect.core.content_identity import title_year
            channel.detected_release_year = title_year(
                channel.raw_data, metadata_year=metadata.year,
                name_year=channel.detected_year, name=channel.name)
            # Genres too: the tags are the one place genre is read from.
            TagRepository(session).set_content_tags(
                channel.id, credit_tags(result.cast, result.director)
                + metadata_genre_tags(result.genres))

            logger.debug(f"Committing metadata for {channel.name}")
            session.commit()
            logger.debug(f"Successfully saved metadata for {channel.name}")
            
        except Exception as e:
            logger.error(f"Failed to save metadata cache for {channel.name}: {type(e).__name__}: {e}", exc_info=True)
            session.rollback()
            raise  # Re-raise to see the full error in the outer handler
