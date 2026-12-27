"""Which recording, if any, is a game's: the auto-recorder and the Sports view both ask."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:                                    # pragma: no cover
    from streamselect.core.recording_manager import RecordingProgress


def game_recording(channel_ids, start: datetime, stop: datetime,
                   rows: "list[RecordingProgress]") -> "RecordingProgress | None":
    """The recording of a GAME: any of its channels, overlapping its window. A sports game
    has many channels, so this is the guide rows' overlap test (``gui/recording_indicators.py``) across them, and
    it also knows a finished one (``RecordingManager.finished()`` rows) so the game can
    say SAVED. Recording beats scheduled beats completed.
    """
    ids = {c for c in channel_ids if c}
    hits = [r for r in rows if r.channel_id in ids and start < r.ends_at and r.starts_at < stop]
    order = {"recording": 0, "scheduled": 1, "completed": 2}
    hits = [r for r in hits if r.state in order]
    return min(hits, key=lambda r: order[r.state]) if hits else None
