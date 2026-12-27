"""The Guide view's channels, and the one way they are filled.

Every Guide tab shows a programme beside its channel's stored fields. Each fetch reads
those fields once, batched (``data/guide_pages.channel_fields``), and hands them to
:meth:`_EpgChannelMaps._absorb_channel_fields`. The view and each tab mixin share this
class, so a test double built from one mixin has the same channels the view does.
"""

from __future__ import annotations

from streamselect.core.guide_shows import GuideChannel, show_key
from streamselect.core.region_codes import normalize_region_code
from streamselect.gui import deferred_config_save as _cfgsave


class _EpgChannelMaps:
    """``_channel_*_map`` dicts and ``_guide_channels``, keyed by channel id."""

    def _init_channel_maps(self) -> None:
        self._channel_name_map: dict[str, str] = {}      # raw name
        self._channel_quality_map: dict[str, str] = {}   # measured tier, else the name's claim
        self._channel_prefix_map: dict[str, str] = {}    # detected_prefix
        self._channel_title_map: dict[str, str] = {}     # detected_title (else the name)
        self._channel_region_map: dict[str, str] = {}    # detected_region
        self._channel_provider_map: dict[str, str] = {}  # source id: Browse's glyph (Q4)
        self._guide_channels: dict[str, GuideChannel] = {}

    def _absorb_channel_fields(self, fields: dict) -> dict[str, str]:
        """Take in ``channel_fields`` (stored detected_* fields, computed at ingestion:
        never parse_channel_name here); returns ``{channel_id: raw name}``."""
        names: dict[str, str] = {}
        for cid, f in fields.items():
            names[cid] = f["name"]
            claimed = (f["detected_quality"] or "").upper()
            channel = GuideChannel(
                cid, f["detected_title"] or f["name"], f["name"],
                normalize_region_code(f["detected_region"] or f["detected_prefix"] or ""),
                claimed, f["measured"], f["height"], f["frame_rate"],
                f["play_count"] or 0, f["last_played"])
            self._guide_channels[cid] = channel
            self._channel_quality_map[cid] = channel.quality
            self._channel_prefix_map[cid] = f["detected_prefix"] or ""
            self._channel_title_map[cid] = channel.title
            self._channel_region_map[cid] = f["detected_region"] or ""
            self._channel_provider_map[cid] = f["provider_id"] or ""
        self._channel_name_map.update(names)
        return names

    def _guide_channel(self, channel_id: str) -> GuideChannel:
        """The channel as the guide draws it; its id alone when nothing is stored."""
        found = self._guide_channels.get(channel_id)
        if found is None:
            name = self._channel_name_map.get(channel_id, channel_id)
            found = GuideChannel(channel_id, self._channel_title_map.get(channel_id, name), name,
                                 claimed=self._channel_quality_map.get(channel_id, ""))
        return found

    # ── the channel you prefer for a show ──────────────────────────────────

    def _preferred_channel(self, title: str) -> str:
        return self.config.guide_channel_prefs.get(show_key(title), "")

    def _set_preferred_channel(self, title: str, channel_id: str) -> None:
        """Always watch *title* on this channel ("" to let the app choose again)."""
        prefs = dict(self.config.guide_channel_prefs)
        if channel_id:
            prefs[show_key(title)] = channel_id
        else:
            prefs.pop(show_key(title), None)
        self.config.guide_channel_prefs = prefs
        _cfgsave.save_soon(self)
        self._on_preference_changed()

    def _on_preference_changed(self) -> None:
        """Hook: redraw whatever ranks channels."""
