"""The Guide view's per-channel display maps, and the one way they are filled.

Every Guide tab shows a programme beside its channel's stored fields (title,
quality, prefix, region, year, audio, source, and play history for ranking).
Each fetch reads those fields once, batched (``data/guide_pages.channel_fields``),
and hands them to :meth:`_EpgChannelMaps._absorb_channel_fields`. The view and
each tab mixin share this class, so a test double built from one mixin has the
same maps and filler the view does.
"""

from __future__ import annotations


class _EpgChannelMaps:
    """``_channel_*_map`` dicts keyed by channel id, and their filler."""

    def _init_channel_maps(self) -> None:
        self._channel_name_map: dict[str, str] = {}      # raw name
        self._channel_quality_map: dict[str, str] = {}   # detected_quality, upper-cased
        self._channel_prefix_map: dict[str, str] = {}    # detected_prefix
        self._channel_title_map: dict[str, str] = {}     # detected_title (else the name)
        self._channel_region_map: dict[str, str] = {}    # detected_region
        self._channel_year_map: dict[str, str] = {}      # detected_year
        self._channel_audio_map: dict[str, str] = {}     # detected_audio's form
        # (play_count, last_played): the watchlist ranks previously watched
        # channels first within a quality tier, without a per-row lookup.
        self._channel_watch_map: dict[str, tuple] = {}
        self._channel_provider_map: dict[str, str] = {}  # source id: Browse's glyph (Q4)

    def _absorb_channel_fields(self, fields: dict) -> dict[str, str]:
        """Fill the maps from ``channel_fields`` (stored detected_* fields,
        computed at ingestion: never parse_channel_name here); returns
        ``{channel_id: raw name}``."""
        names: dict[str, str] = {}
        for cid, f in fields.items():
            names[cid] = f["name"]
            if f["detected_quality"]:
                self._channel_quality_map[cid] = f["detected_quality"].upper()
            self._channel_prefix_map[cid] = f["detected_prefix"] or ""
            self._channel_title_map[cid] = f["detected_title"] or f["name"]
            self._channel_region_map[cid] = f["detected_region"] or ""
            self._channel_year_map[cid] = f["detected_year"] or ""
            if f["detected_audio"]:
                self._channel_audio_map[cid] = f["detected_audio"].get("form", "") or ""
            self._channel_watch_map[cid] = (f["play_count"] or 0, f["last_played"])
            self._channel_provider_map[cid] = f["provider_id"] or ""
        self._channel_name_map.update(names)
        return names
