"""Provider data loading and management"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from PyQt6.QtCore import QThread, pyqtSignal
from loguru import logger

from streamselect.core.models import Provider
from streamselect.data.catalog_store import (
    _BAND_CATEGORIZE, _BAND_FETCH, _BAND_PREFIX, _BAND_STATS, _BAND_TAGS,
    CatalogStoreMixin,
)
from streamselect.data.series_store import SeriesStoreMixin
from streamselect.core.repositories.provider import persist_url_stats
from streamselect.core.repositories.channel_identity import resolve_channel_ids
from streamselect.providers.factory import get_provider

if TYPE_CHECKING:  # pragma: no cover - typing only
    from streamselect.core.database import Database


class ProviderLoadThread(CatalogStoreMixin, QThread):
    """Background thread for loading provider data into database"""

    finished = pyqtSignal(bool, str)  # success, message
    progress = pyqtSignal(int, int, str)  # current, total, message

    def __init__(self, provider: Provider, db: Database,
                 separators: list[str] | None = None,
                 language_groups: dict | None = None,
                 quality_groups: dict | None = None,
                 platform_groups: dict | None = None,
                 regional_groups: dict | None = None,
                 kind: str = "full"):
        """
        Args:
            kind: "full" (default) fetches live+VOD+series, the historical
                behaviour. "live_only" (LIVE-1) fetches ONLY
                ``get_live_streams``; categorize/prefix/tag run over the live
                rows only (``_media_scope``) and the vanished-channel prune is
                skipped, so untouched VOD/series rows are not taken for gone.
        """
        super().__init__()
        self.provider = provider
        self.db = db
        self._separators = separators
        self._language_groups = language_groups or {}
        self._quality_groups = quality_groups or {}
        self._platform_groups = platform_groups or {}
        self._regional_groups = regional_groups or {}
        self.kind = kind
        self._media_scope = ("live",) if kind == "live_only" else None
        self.prefix_stats: dict | None = None  # populated after run; read by main thread
        self._changed_detected_ids: set[str] = set()  # DERIVE-1: set by _store_channels
    
    def run(self):
        """Load provider data"""
        try:
            asyncio.run(self.load_provider())
        except Exception as e:
            logger.error(f"Provider load error: {e}")
            self.finished.emit(False, str(e))
    
    async def load_provider(self):
        """Load provider data using provider plugin"""
        _t_start = time.monotonic()
        provider_plugin = get_provider(self.provider.type)
        if not provider_plugin:
            self.finished.emit(False, f"Unknown provider type: {self.provider.type}")
            return

        def on_progress(current, total, message):
            # Scale fetch progress into _BAND_FETCH so the bar never overshoots
            # the store/parse phases — keeps the overall refresh bar monotonic.
            _fs, _fe = _BAND_FETCH
            pct = int(current / total * (_fe - _fs)) if total else _fs
            self.progress.emit(pct, 100, message)

        # LIVE-1: kind="live_only" restricts the fetch to get_live_streams —
        # measured on a user's two sources, that single call returns the
        # COMPLETE live catalog (many/5.0MB/1.6s; many/18.7MB/3.9s),
        # byte-identical to the live half of a full refresh.
        channels = await provider_plugin.fetch_channels(
            self.provider, progress_callback=on_progress,
            media_types=set(self._media_scope) if self._media_scope else None,
        )
        _t_fetched = time.monotonic()

        # Ids from the database's (source, type, number) index, BEFORE anything keys on
        # them: live 25529 and series 25529 are two channels (channel_identity.py).
        channels = resolve_channel_ids(self.db, self.provider.id, channels)
        # Deduplicate by id: a source can list one channel in several categories.
        seen: dict[str, object] = {}
        for ch in channels:
            seen[ch.id] = ch
        if len(seen) < len(channels):
            logger.warning(f"{self.provider.name}: dropped {len(channels) - len(seen):,} channels "
                           "listed more than once (same type and number in several categories)")
        channels = list(seen.values())

        total = len(channels)
        logger.info(f"Loaded {total:,} items from {self.provider.name}")

        # Refresh account info in the background while channels are being stored
        await self._refresh_account_info(provider_plugin)

        # Persist updated URL success/failure counts (+ timestamps) back to the
        # DB — the in-memory ProviderURL objects were updated by UrlCycler
        # during fetch_channels()/_refresh_account_info() above.
        persist_url_stats(self.db, self.provider)
        
        self._store_catalog(channels, total)

        _t_stored = time.monotonic()

        # Phase: categorize special content (PPV / Events / Sports)
        self.progress.emit(_BAND_CATEGORIZE[0], 100, "Categorizing content (PPV/Events/Sports)…")
        self._categorize_special_content()
        _t_categorized = time.monotonic()

        # Phase: detect channel prefixes
        self.progress.emit(_BAND_PREFIX[0], 100, "Detecting channel prefixes…")
        self._update_prefixes_in_thread()
        _t_prefixed = time.monotonic()

        # Phase: compute content tags (decomposer) for just-loaded channels
        self.progress.emit(_BAND_TAGS[0], 100, "Computing content tags…")
        self._update_tags_in_thread()
        _t_tagged = time.monotonic()

        # Phase: compute prefix stats for the filter bar
        self.progress.emit(_BAND_STATS[0], 100, "Updating filter statistics…")
        self._compute_prefix_stats_in_thread()
        _t_statted = time.monotonic()

        # Total + per-phase wall-clock for this refresh — debug visibility into
        # where the time goes (the content-tagging phase dominates large sources).
        def _fmt(secs: float) -> str:
            return f"{int(secs // 60)}m{secs % 60:04.1f}s" if secs >= 60 else f"{secs:.1f}s"
        logger.info(
            f"Refreshed {self.provider.name}: {total:,} channels in {_fmt(_t_statted - _t_start)} "
            f"[fetch {_fmt(_t_fetched - _t_start)} · store {_fmt(_t_stored - _t_fetched)} · "
            f"categorize {_fmt(_t_categorized - _t_stored)} · prefixes {_fmt(_t_prefixed - _t_categorized)} · "
            f"tags {_fmt(_t_tagged - _t_prefixed)} · stats {_fmt(_t_statted - _t_tagged)}]"
        )

        _kind_label = "live channels" if self.kind == "live_only" else "channels"
        self.progress.emit(100, 100, f"Loaded {total:,} {_kind_label}")

        # If we loaded 0 channels, report as failure — this may indicate a timeout,
        # rate limit, network error, or an empty provider. The user needs visibility.
        if total == 0:
            self.finished.emit(False,
                f"Connected to {self.provider.name}, but received 0 {_kind_label} — the server may be slow, "
                f"rate-limited, or returned no content. Check the logs and try again.")
        else:
            self.finished.emit(True, f"Loaded {total:,} {_kind_label} successfully")

    async def _refresh_account_info(self, provider_plugin) -> None:
        """Fetch and store fresh account/subscription info after a channel load."""
        if not hasattr(provider_plugin, "fetch_account_info"):
            return
        try:
            info = await provider_plugin.fetch_account_info(self.provider)
            if not info:
                return
            try:
                name = self._store_account_info(info)
                if name is not None:
                    logger.info(f"Account info refreshed for '{self.provider.name}': "
                                f"status={info.get('status')}")
            except Exception as e:
                logger.warning(f"Failed to store account info: {e}")
        except Exception as e:
            logger.warning(f"Failed to fetch account info during load: {e}")


class ProviderTestThread(QThread):
    """Background thread for testing provider connection"""
    result = pyqtSignal(bool, str)  # success, message
    progress = pyqtSignal(str)  # status message
    def __init__(self, provider_type: str, url: str, username: str, password: str):
        super().__init__()
        self.provider_type = provider_type
        self.url = url
        self.username = username
        self.password = password
    def run(self):
        """Run connection test"""
        try:
            asyncio.run(self.test_provider())
        except Exception as e:
            logger.error(f"Connection test error: {e}")
            self.result.emit(False, str(e))
    
    async def test_provider(self):
        """Test provider connection using provider plugin"""
        self.progress.emit("Testing connection...")
        
        # Get provider plugin
        provider_plugin = get_provider(self.provider_type)
        if not provider_plugin:
            self.result.emit(False, f"Unknown provider type: {self.provider_type}")
            return
        
        # Test connection
        self.progress.emit("Checking DNS and connectivity...")
        success, error = await provider_plugin.test_connection(self.url, self.username, self.password)
        
        if not success:
            self.result.emit(False, f"Connection failed: {error}")
            return
        
        self.result.emit(True, "Connection successful!")


class SeriesLoadThread(SeriesStoreMixin, QThread):
    """Background thread for loading series details (seasons and episodes)"""
    
    finished = pyqtSignal(bool, str, object)  # success, message, series_data
    progress = pyqtSignal(str)  # status message
    def __init__(self, provider: Provider, series_id: str, series_name: str, db: Database,
                 year_settings: tuple[str, str] = ("running", "episodes")):
        super().__init__()
        self.year_settings = year_settings   # (latest-episode-this-year, which source wins)
        self.provider = provider
        self.series_id = series_id
        self.series_name = series_name
        self.db = db
    
    def run(self):
        """Load series details"""
        try:
            asyncio.run(self.load_series())
        except Exception as e:
            logger.error(f"Series load error: {e}")
            self.finished.emit(False, str(e), None)
    
    async def load_series(self):
        """Load series details using provider plugin"""
        self.progress.emit(f"Fetching series information for {self.series_name}...")
        
        # Get provider plugin
        provider_plugin = get_provider(self.provider.type)
        if not provider_plugin:
            self.finished.emit(False, f"Unknown provider type: {self.provider.type}", None)
            return
        
        # Fetch series information
        series_data = await provider_plugin.fetch_series_info(self.provider, self.series_id)

        # Persist the URL success/failure stats UrlCycler recorded on
        # self.provider.urls during the cycling above — this thread has its
        # own Database handle and never goes through ProviderLoadThread's
        # write-back, so nothing else would ever make these durable.
        persist_url_stats(self.db, self.provider)

        if not series_data:
            self.finished.emit(False, "Could not fetch series information", None)
            return
        
        # Handle case where API returns unexpected format
        if not isinstance(series_data, dict):
            logger.error(f"Expected dict from fetch_series_info, got {type(series_data)}")
            self.finished.emit(False, f"Unexpected API response format: {type(series_data)}", None)
            return
        
        self.progress.emit("Storing seasons and episodes...")

        season_count = self._store_series(series_data)

        # Message is shown by on_series_loaded as "Loaded {message}" — don't repeat
        # the word here (was producing "Loaded Loaded N seasons").
        self.finished.emit(True, f"{season_count} seasons", series_data)

