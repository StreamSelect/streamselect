"""Metadata provider management and coordination"""
import asyncio
from typing import Any, Optional, Dict, List
from datetime import datetime, timedelta
from collections import deque

from loguru import logger

from streamselect.metadata_providers.base import MetadataProviderPlugin, MetadataResult
from streamselect.data.metadata_cache import MetadataCacheMixin


class RateLimiter:
    """Simple rate limiter for API calls"""
    
    def __init__(self, max_requests: int, time_window: int):
        """Initialize rate limiter
        
        Args:
            max_requests: Maximum number of requests allowed
            time_window: Time window in seconds
        """
        self.max_requests = max_requests
        self.time_window = time_window
        self.requests = deque()  # Timestamps of recent requests
    
    def can_request(self) -> bool:
        """Check if a request can be made now"""
        if self.max_requests == 0:  # No limit
            return True
        
        now = datetime.now()
        cutoff = now - timedelta(seconds=self.time_window)
        
        # Remove old requests outside time window
        while self.requests and self.requests[0] < cutoff:
            self.requests.popleft()
        
        return len(self.requests) < self.max_requests
    
    def record_request(self):
        """Record that a request was made"""
        if self.max_requests == 0:  # No limit
            return
        
        self.requests.append(datetime.now())
    
    async def wait_if_needed(self):
        """Wait until a request can be made"""
        while not self.can_request():
            await asyncio.sleep(0.1)  # Wait 100ms and check again
        
        self.record_request()


class MetadataProviderRegistry:
    """Registry for metadata provider plugins.

    Config-aware (wave4/external-metadata-providers): when constructed with a
    ``config`` (the app ``Config``, or any object exposing the same
    ``metadata_*`` attributes), :meth:`get_enabled` additionally honors three
    previously-dead settings — this is their single enforcement chokepoint,
    so no other call site needs to re-check them:

    - ``metadata_enabled`` — master switch; ``False`` means "consult nobody".
    - ``metadata_enabled_providers`` — allow-list by ``name``; when non-empty,
      only listed providers are consulted (each still also gated by its own
      ``is_enabled()``, e.g. an empty API key).
    - ``metadata_provider_priority`` — an explicit ``name`` order that wins
      over :meth:`MetadataProviderPlugin.get_priority`; a provider absent from
      the list keeps its own priority and sorts after every listed provider.

    ``config=None`` (the default) preserves the original behavior exactly —
    every provider is priority-ordered by its own ``get_priority()`` and
    gated only by its own ``is_enabled()``.
    """

    def __init__(self, config: Any = None):
        self.providers: Dict[str, MetadataProviderPlugin] = {}
        self.priority_order: List[str] = []
        self.config = config

    def register(self, provider: MetadataProviderPlugin):
        """Register a metadata provider

        Args:
            provider: MetadataProviderPlugin instance
        """
        self.providers[provider.name] = provider
        self._update_priority_order()
        logger.info(f"Registered metadata provider: {provider.display_name} "
                   f"(priority={provider.get_priority()})")

    def unregister(self, name: str):
        """Unregister a provider by name"""
        if name in self.providers:
            del self.providers[name]
            self._update_priority_order()
            logger.info(f"Unregistered metadata provider: {name}")

    def get(self, name: str) -> Optional[MetadataProviderPlugin]:
        """Get provider by name"""
        return self.providers.get(name)

    def get_all(self) -> List[MetadataProviderPlugin]:
        """Get all registered providers in priority order"""
        self._update_priority_order()  # config's priority list can change between calls
        return [self.providers[name] for name in self.priority_order
                if name in self.providers]

    def get_enabled(self) -> List[MetadataProviderPlugin]:
        """Get enabled providers in priority order.

        Applies the config gates documented on the class, then each
        provider's own :meth:`MetadataProviderPlugin.is_enabled` (e.g. an
        empty API key) — a provider must pass both to be consulted.
        """
        if self.config is not None and not getattr(self.config, "metadata_enabled", True):
            logger.debug("metadata_enabled=False — no metadata provider will be consulted")
            return []

        allowed: Optional[set] = None
        if self.config is not None:
            raw = getattr(self.config, "metadata_enabled_providers", None)
            if raw:
                allowed = set(raw)

        return [
            p for p in self.get_all()
            if (allowed is None or p.name in allowed) and p.is_enabled()
        ]

    def _effective_priority(self, name: str, provider: MetadataProviderPlugin) -> tuple[int, int]:
        """Sort key: config's explicit order first, provider's own priority as tiebreak.

        A provider named in ``config.metadata_provider_priority`` sorts by its
        (0-based) position in that list, ahead of every unlisted provider;
        unlisted providers keep relative order via their own ``get_priority()``.
        """
        priority_list: List[str] = []
        if self.config is not None:
            priority_list = list(getattr(self.config, "metadata_provider_priority", None) or [])
        if name in priority_list:
            return (priority_list.index(name), provider.get_priority())
        return (len(priority_list), provider.get_priority())

    def _update_priority_order(self):
        """Sort providers by config priority override, then own priority (lower = higher)."""
        items = list(self.providers.items())
        items.sort(key=lambda x: self._effective_priority(x[0], x[1]))
        self.priority_order = [name for name, _ in items]
        logger.debug(f"Provider priority order: {self.priority_order}")


class MetadataManager(MetadataCacheMixin):
    """Manages metadata fetching with plugin fallback chain
    
    Features:
    - Three-tier loading: Database cache → Provider data → External APIs
    - Rate limiting per provider
    - Intelligent merging of partial results
    - Cache staleness detection
    """
    
    def __init__(self, registry: MetadataProviderRegistry, database, config=None):
        """Initialize metadata manager
        
        Args:
            registry: MetadataProviderRegistry with registered providers
            database: Database instance
            config: The app's ``Config``; without one, its defaults
        """
        self.registry = registry
        self._config = config
        self.db = database
        self.rate_limiters: Dict[str, RateLimiter] = {}
        
        # Create rate limiters for each provider
        self._init_rate_limiters()
    
    def _keep_days(self, old_title: bool) -> int:
        """Days a title's stored details last before they are looked up again
        (Settings, Metadata); *old_title*: more than two years old."""
        if self._config is None:
            return 90 if old_title else 30
        return int(self._config.metadata_old_content_ttl_days if old_title
                   else self._config.metadata_cache_ttl_days)

    def _init_rate_limiters(self):
        """Initialize rate limiters for all providers"""
        for provider in self.registry.get_all():
            max_requests, time_window = provider.get_rate_limit()
            if max_requests > 0:
                self.rate_limiters[provider.name] = RateLimiter(max_requests, time_window)
                logger.debug(f"Rate limiter for {provider.name}: "
                           f"{max_requests} requests per {time_window}s")
    
    async def get_metadata(self, channel_id: str,
                          force_refresh: bool = False) -> Optional[MetadataResult]:
        """Get metadata using plugin fallback chain

        Session hygiene: the DB is touched in two short, separate scopes — a
        read (channel identity + cache check) BEFORE any network call, and a
        write (persist the merged result) only AFTER every provider network
        call has returned. No session is held open while awaiting
        ``provider.get_details()`` — those calls are unbounded network I/O and
        holding a session (with `database.py`'s single-writer SQLite) across
        them starved concurrent bulk writers (a Migration Center pass) of the
        write lock long enough to exceed the 30s busy_timeout (a user's log). See the design notes.

        Args:
            channel_id: Channel ID to fetch metadata for
            force_refresh: If True, bypass cache and fetch fresh data

        Returns:
            MetadataResult with merged data from all providers, or None
        """
        logger.debug(f"=== get_metadata called for channel_id={channel_id}, force_refresh={force_refresh}")
        try:
            lookup = self._load_channel_for_metadata(channel_id, force_refresh)
        except Exception as e:
            logger.error(f"Error reading channel for metadata fetch {channel_id}: {e}", exc_info=True)
            return None
        if lookup is None:
            return None
        cached_result, stale_result, ch_name, ch_media_type = lookup
        if cached_result is not None:
            logger.debug(f"Using cached metadata for {ch_name}")
            return cached_result

        # ── Network phase: NO DB session open for the duration of this loop ──
        result = MetadataResult()
        providers_tried = []

        logger.debug(f"Trying {len(self.registry.get_enabled())} enabled providers for {ch_name}")

        for provider in self.registry.get_enabled():
            # Skip if not supported for this media type
            if ch_media_type not in provider.supported_media_types:
                logger.debug(f"Skipping {provider.name}: doesn't support {ch_media_type}")
                continue

            # Rate limit check
            if not await self._check_rate_limit(provider.name):
                logger.debug(f"Rate limit reached for {provider.name}, skipping")
                continue

            try:
                logger.debug(f"Fetching metadata from {provider.name} for {ch_name}")

                # Fetch from provider (network I/O — deliberately no session open here)
                partial = await provider.get_details(
                    channel_id,
                    media_type=ch_media_type
                )

                if partial:
                    logger.debug(f"{provider.name} returned: title={partial.title}, plot={'Yes' if partial.plot else 'No'}, poster={'Yes' if partial.poster_url else 'No'}")
                    providers_tried.append(provider.name)

                    # Merge partial result (fill in missing fields only)
                    result.merge(partial)

                    # If all important fields populated, stop early
                    if result.is_complete():
                        logger.debug(f"Metadata complete after {provider.name}")
                        break
                else:
                    logger.debug(f"{provider.name} returned None")

            except Exception as e:
                logger.warning(f"Metadata fetch failed from {provider.name}: {e}", exc_info=True)
                continue

        logger.debug(f"Merged result: title={result.title}, plot={'Yes' if result.plot else 'No'}, poster={'Yes' if result.poster_url else 'No'}")

        # Save to cache if we got any data
        if not (result.title or result.plot or result.poster_url):
            # The refetch came back empty. That is a statement about the
            # PROVIDERS, not about the title — so if we already had something
            # stored, keep showing it rather than reporting the title has no
            # metadata. Returning None here is what left a details pane blank
            # beside a results row that was still rendering the poster.
            if stale_result is not None:
                logger.debug(f"Refetch returned nothing for {ch_name} — keeping stored metadata")
                return stale_result
            logger.debug(f"No metadata found for {ch_name}")
            return None

        try:
            stored = self._persist_metadata_cache(
                channel_id, result, providers_tried, ch_name
            )
        except Exception as e:
            logger.error(f"Error saving metadata for {channel_id}: {e}", exc_info=True)
            return result
        # Return what is NOW STORED, not the raw provider merge: the write
        # deliberately keeps fields the refetch did not supply (see
        # ``_fill_if_present``), so the stored row is the complete picture and
        # the raw result is only the part that came back this time. Returning
        # the latter would show a details pane less than the database holds.
        return stored if stored is not None else result

    async def _check_rate_limit(self, provider_name: str) -> bool:
        """Check and wait for rate limit if needed
        
        Args:
            provider_name: Name of provider to check
        
        Returns:
            True if request can proceed
        """
        if provider_name in self.rate_limiters:
            limiter = self.rate_limiters[provider_name]
            if not limiter.can_request():
                await limiter.wait_if_needed()
            else:
                limiter.record_request()
        
        return True
    
    @staticmethod
    def _derive_year(year: int | None, release_date: str | None) -> int | None:
        """Return year, falling back to the first 4 chars of release_date if year is absent.

        Called at ingestion (before writing to DB) and at read time (for rows cached before
        the ingestion fix landed). After this runs, callers read .year directly — no runtime
        derivation anywhere else.
        """
        if year:
            return year
        if release_date:
            try:
                return int(release_date[:4])
            except (ValueError, IndexError):
                pass
        return None

