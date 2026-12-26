"""Titles the user keeps apart from their other copies ("not the same show")."""

from __future__ import annotations

from streamselect.gui import deferred_config_save as _cfgsave


def set_shown_separately(owner, channel_id: str, separate: bool) -> None:
    """Remember whether this title is left out of the grouping of copies.

    *owner* is the widget holding ``config``; the save is deferred through it.
    """
    kept = list(getattr(owner.config, "rec_dedupe_overrides", []))
    if (channel_id in kept) == separate:
        return
    kept.append(channel_id) if separate else kept.remove(channel_id)
    owner.config.rec_dedupe_overrides = kept
    _cfgsave.save_soon(owner)
